#!/usr/bin/env bash
set -euo pipefail

sudo sysctl -w vm.max_map_count=524288
docker run -d --name nt548-lab-sonar -p 127.0.0.1:9000:9000 sonarqube:community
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
echo 'Creating the pipeline analysis token'
token=$(curl -fsS -u "admin:$password" -X POST http://127.0.0.1:9000/api/user_tokens/generate \
    --data-urlencode 'name=nt548-lab-ci' | jq -er '.token')
printf '::add-mask::%s\n' "$token"
printf 'NT548_SONAR_TOKEN=%s\n' "$token" >> "$GITHUB_ENV"
