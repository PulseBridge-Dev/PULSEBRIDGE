#!/usr/bin/env bash
set -euo pipefail
[[ -f /.dockerenv && -f /backup.sh && ! -e /run/secrets/mongo-config ]]
export HOME=/tmp
mkdir -p /tmp/db
mongod --dbpath /tmp/db --bind_ip 127.0.0.1 --fork --logpath /tmp/test.log >/dev/null
echo 'uri: "mongodb://127.0.0.1:27017/"' > /run/secrets/mongo-config
age-keygen -o /tmp/key 2>/dev/null
export PB_BACKUP_RECIPIENT=$(age-keygen -y /tmp/key)
export PB_BACKUP_DATABASE=fixture
mongosh --quiet --eval 'db.getSiblingDB("fixture").events.insertOne({_id:"evt_1",source:"sample"})'
bash /backup.sh once
age -d -i /tmp/key /archives/fixture/*.age | mongorestore --gzip --archive --nsFrom='fixture.*' --nsTo='restored.*' --quiet
mongosh --quiet --eval 'if (db.getSiblingDB("restored").events.countDocuments({_id:"evt_1",source:"sample"}) !== 1) quit(1); print("restore verified")'
echo 'invalid: config' > /run/secrets/mongo-config
if bash /backup.sh once; then exit 1; fi
test "$(find /archives/fixture -type f | wc -l)" = 1
echo "failed dump left previous archive intact"
