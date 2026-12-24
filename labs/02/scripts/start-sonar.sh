#!/usr/bin/env bash
set -euo pipefail

sudo sysctl -w vm.max_map_count=524288
docker run -d --name nt548-lab-sonar -p 127.0.0.1:9000:9000 sonarqube:community@sha256:823d10b1fb7b1524c9abd339f13caefbe52a5d1e26f5b3d436099b0aa7e941dc
for attempt in $(seq 1 90); do
    status=$(curl -fs http://127.0.0.1:9000/api/system/status | jq -r '.status' || true)
    if [[ "$status" == UP ]]; then break; fi
    if [[ $attempt == 90 ]]; then
        docker logs --tail 60 nt548-lab-sonar
        exit 1
    fi
    sleep 4
done
password="Aa1!$(openssl rand -hex 20)"
printf '::add-mask::%s\n' "$password"
echo 'Configuring the temporary SonarQube admin account'
curl --fail-with-body -sS -u admin:admin -X POST http://127.0.0.1:9000/api/users/change_password \
    --data-urlencode 'login=admin' --data-urlencode 'previousPassword=admin' \
    --data-urlencode "password=$password"
echo 'Creating the analysis project'
curl --fail-with-body -sS -u "admin:$password" -X POST http://127.0.0.1:9000/api/projects/create \
    --data-urlencode 'project=nt548-8d-lab' --data-urlencode 'name=NT548 8D Copilot' >/dev/null
echo 'Creating the quality gate from the accepted baseline'
sonar_post() {
    local path=$1; shift
    curl --fail-with-body -sS -u "admin:$password" -X POST "http://127.0.0.1:9000/api/$path" "$@" >/dev/null
}
# The pinned source has known findings. The scan fails when a count rises above this baseline.
sonar_post qualitygates/create --data-urlencode 'name=nt548-baseline'
while read -r metric limit; do
    sonar_post qualitygates/create_condition --data-urlencode 'gateName=nt548-baseline' \
        --data-urlencode "metric=$metric" --data-urlencode 'op=GT' --data-urlencode "error=$limit"
done <<'LIMITS'
bugs 13
vulnerabilities 1
code_smells 10
LIMITS
sonar_post qualitygates/select --data-urlencode 'gateName=nt548-baseline' --data-urlencode 'projectKey=nt548-8d-lab'
echo 'Creating the pipeline analysis token'
token=$(curl -fsS -u "admin:$password" -X POST http://127.0.0.1:9000/api/user_tokens/generate \
    --data-urlencode 'name=nt548-lab-ci' | jq -er '.token')
printf '::add-mask::%s\n' "$token"
printf 'NT548_SONAR_TOKEN=%s\n' "$token" >> "$GITHUB_ENV"
