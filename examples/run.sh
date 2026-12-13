#!/usr/bin/env bash
#
# Deploy one of the example three-tier applications against a local minis3ns.
#
#   ./run.sh                 # small, the default
#   ./run.sh large
#   ./run.sh small --plan-only
#   ./run.sh large --destroy
#
# The script starts the emulator if nothing is already listening, generates the provider
# configuration that pins every endpoint at localhost, bootstraps the project and service
# accounts the provider cannot create itself, and then applies. After a successful apply it
# runs `plan -detailed-exitcode`, which must come back empty: a field the emulator does not
# return the way the provider expects shows up as permanent drift, and that is a bug worth
# failing on rather than a cosmetic difference.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
readonly DEFAULT_FORM_FACTOR="small"
readonly EMULATOR_HOST="localhost"
readonly EMULATOR_PORT="4599"
readonly EMULATOR_ENDPOINT="http://${EMULATOR_HOST}:${EMULATOR_PORT}"
readonly HEALTH_URL="${EMULATOR_ENDPOINT}/_minis3ns/health"
readonly STARTUP_TIMEOUT_SECONDS=30

# Populated by start_emulator when this script is the one that started it, so the trap only
# stops an emulator we own and leaves a developer's own session alone.
EMULATOR_PID=""

# shellcheck source=examples/lib/bootstrap.sh
source "${SCRIPT_DIR}/lib/bootstrap.sh"

err() {
  echo "run.sh: $*" >&2
  exit 1
}

log() {
  echo "==> $*" >&2
}

usage() {
  cat >&2 <<'EOF'
Usage: run.sh [small|large] [--plan-only|--destroy]

  small        one VM, one HTTP load balancer, one Cloud SQL instance (default)
  large        three-VM scale set, HTTPS load balancer with Cloud Armor, Cloud SQL with a
               read replica, a GKE Autopilot cluster and Pub/Sub between them

  --plan-only  stop after the plan; change nothing
  --destroy    tear the deployment down

The emulator keeps everything in memory. If this script started it, it also stops it on the
way out — so the deployment lives only for the run. To keep it, start the emulator yourself
first and every invocation will reuse it:

  minis3ns serve &
  ./run.sh large            # applies
  ./run.sh large --destroy  # tears the same deployment down
EOF
  exit 2
}

# Resolve the OpenTofu or Terraform binary.
#
# Outputs:
#   The binary name on stdout.
resolve_iac_binary() {
  local binary
  for binary in tofu terraform; do
    if command -v "${binary}" >/dev/null 2>&1; then
      echo "${binary}"
      return 0
    fi
  done
  err "neither 'tofu' nor 'terraform' is on PATH — install OpenTofu: https://opentofu.org"
}

emulator_is_up() {
  curl -sSf -o /dev/null "${HEALTH_URL}" 2>/dev/null
}

# Start minis3ns in the background unless one is already answering.
start_emulator() {
  if emulator_is_up; then
    log "using the minis3ns already listening on ${EMULATOR_ENDPOINT}"
    return 0
  fi

  command -v minis3ns >/dev/null 2>&1 ||
    err "minis3ns is not on PATH — install it with 'pip install -e .' from the repository root"

  log "starting minis3ns on ${EMULATOR_ENDPOINT}"
  minis3ns serve --host "127.0.0.1" --port "${EMULATOR_PORT}" >/dev/null 2>&1 &
  EMULATOR_PID="$!"

  local waited=0
  until emulator_is_up; do
    if ! kill -0 "${EMULATOR_PID}" 2>/dev/null; then
      EMULATOR_PID=""
      err "minis3ns exited while starting up"
    fi
    if ((waited >= STARTUP_TIMEOUT_SECONDS)); then
      err "minis3ns did not become ready within ${STARTUP_TIMEOUT_SECONDS}s"
    fi
    sleep 1
    ((waited += 1))
  done
}

# Whether the emulator holds this project — "no" only for a definite 404.
#
# Anything else (a connection reset, a proxy in the way, a 5xx) is an unknown, not an absence,
# and the caller deletes state on an absence.
#
# Arguments:
#   Project id.
# Returns:
#   0 if present, 1 if definitely absent, 2 if the answer is unknown.
project_exists() {
  local status
  status="$(curl -sS -o /dev/null -w '%{http_code}' \
    "${EMULATOR_ENDPOINT}/cloudresourcemanager/v3/projects/$1" 2>/dev/null)" || return 2

  case "${status}" in
    200) return 0 ;;
    404) return 1 ;;
    *) return 2 ;;
  esac
}

# Drop Terraform state the emulator cannot possibly match.
#
# minis3ns keeps its resources in memory unless MINIS3NS_PERSIST is set, so a restart empties
# it. If the project is gone then everything this example created is gone with it, and state
# left over from an earlier run describes resources that no longer exist — which Terraform
# discovers during the refresh, before it can enable the APIs needed to read them.
#
# Arguments:
#   Project id, environment directory.
discard_stale_state() {
  local project_id="$1" environment_dir="$2" absent=0
  project_exists "${project_id}" || absent="$?"

  # Only a definite 404 justifies deleting state. An unknown answer leaves it alone and lets
  # Terraform fail loudly, which is recoverable; deleting state on a transient error is not.
  ((absent == 1)) || return 0
  compgen -G "${environment_dir}/terraform.tfstate*" >/dev/null || return 0

  log "discarding state from an earlier run — the emulator no longer has ${project_id}"
  rm -f "${environment_dir}"/terraform.tfstate*
}

# Stop the emulator, but only if this script started it.
stop_emulator() {
  [[ -n "${EMULATOR_PID}" ]] || return 0
  log "stopping the minis3ns this run started"
  kill "${EMULATOR_PID}" 2>/dev/null || true
  wait "${EMULATOR_PID}" 2>/dev/null || true
}

# Read a variable's value out of a tfvars file.
#
# Arguments:
#   tfvars path, variable name.
# Outputs:
#   The unquoted value on stdout.
tfvars_value() {
  local file="$1" name="$2" value
  # First match only: a duplicated key would otherwise yield a multi-line value, which then
  # travels into a URL and a JSON body.
  value="$(sed -n "s/^[[:space:]]*${name}[[:space:]]*=[[:space:]]*\"\([^\"]*\)\".*/\1/p" "${file}" |
    head -n 1)"
  [[ -n "${value}" ]] || err "${name} is not set in ${file}"
  # The value reaches a URL path and a JSON string, so keep it to what a project id can be.
  [[ "${value}" =~ ^[A-Za-z0-9:_-]+$ ]] ||
    err "${name} in ${file} is not a plain identifier: ${value}"
  echo "${value}"
}

main() {
  local form_factor="" action="apply"

  local argument
  for argument in "$@"; do
    case "${argument}" in
      small | large)
        [[ -z "${form_factor}" ]] || usage
        form_factor="${argument}"
        ;;
      --plan-only | --destroy)
        # Taking the last flag would silently destroy when the user asked to change nothing.
        [[ "${action}" == "apply" ]] || usage
        action="${argument#--}"
        action="${action%-only}"
        ;;
      -h | --help) usage ;;
      *)
        echo "run.sh: unknown argument '${argument}'" >&2
        usage
        ;;
    esac
  done
  form_factor="${form_factor:-${DEFAULT_FORM_FACTOR}}"

  local iac environment_dir
  iac="$(resolve_iac_binary)"
  environment_dir="${SCRIPT_DIR}/${form_factor}/environments/dev"
  [[ -d "${environment_dir}" ]] || err "no such form factor: ${form_factor}"

  trap stop_emulator EXIT
  start_emulator

  local project_id
  project_id="$(tfvars_value "${environment_dir}/terraform.tfvars" project_id)"
  discard_stale_state "${project_id}" "${environment_dir}"

  log "generating provider.tf for ${project_id}"
  minis3ns tf-provider \
    --host "${EMULATOR_HOST}" \
    --port "${EMULATOR_PORT}" \
    --project "${project_id}" >"${environment_dir}/provider.tf"

  log "bootstrapping the project and its service accounts"
  create_project "${EMULATOR_ENDPOINT}" "${project_id}"

  # Only what the form factor's variables.tf declares: a value for an undeclared variable is
  # a warning on every plan, and an unused declaration is a tflint finding.
  local -a values=(
    "app_service_account_email=$(create_service_account \
      "${EMULATOR_ENDPOINT}" "${project_id}" "${form_factor}-app" "Application tier")"
  )
  if [[ "${form_factor}" == "large" ]]; then
    values+=(
      "gke_service_account_email=$(create_service_account \
        "${EMULATOR_ENDPOINT}" "${project_id}" "${form_factor}-workload" "GKE workload")"
      "project_number=$(project_number "${EMULATOR_ENDPOINT}" "${project_id}")"
    )
  fi
  write_tfvars "${environment_dir}" "${values[@]}"

  log "${iac} init"
  "${iac}" -chdir="${environment_dir}" init -input=false >/dev/null

  case "${action}" in
    plan)
      log "${iac} plan"
      "${iac}" -chdir="${environment_dir}" plan -input=false
      ;;
    destroy)
      log "${iac} destroy"
      "${iac}" -chdir="${environment_dir}" destroy -input=false -auto-approve
      ;;
    apply)
      log "${iac} apply"
      "${iac}" -chdir="${environment_dir}" apply -input=false -auto-approve

      # The assertion that matters. A clean apply proves the API accepted the request; an
      # empty plan proves it answered with what the provider expected to read back.
      log "checking for drift"
      if ! "${iac}" -chdir="${environment_dir}" plan -input=false -detailed-exitcode >/dev/null; then
        "${iac}" -chdir="${environment_dir}" plan -input=false
        err "the ${form_factor} deployment plans dirty — see the diff above"
      fi
      log "no drift"

      "${iac}" -chdir="${environment_dir}" output
      ;;
  esac
}

main "$@"
