# Run from the repo with .\backend\start_local.ps1. Atlas settings are not used.
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $python = (Resolve-Path 'backend/.venv/Scripts/python.exe').Path
    $storage = Join-Path $PWD 'tmp/mongo-day78'
    $server = Get-NetTCPConnection -LocalPort 27047 -State Listen -ErrorAction SilentlyContinue
    if (!$server) {
        New-Item -ItemType Directory -Force -Path $storage | Out-Null
        $mongo = Start-Process -WindowStyle Hidden -FilePath 'mongod.exe' -PassThru -ArgumentList @(
            '--dbpath', ('"{0}"' -f $storage), '--bind_ip', '127.0.0.1', '--port', '27047',
            '--replSet', 'pbdev', '--logpath', ('"{0}\mongod.log"' -f $storage), '--logappend'
        )
        $ownerId = $mongo.Id
    } else {
        $ownerId = $server.OwningProcess
    }

    # Never initialize a different MongoDB installation on an occupied port.
    @'
import sys, time
from pathlib import Path
from pymongo import MongoClient
from pymongo.errors import OperationFailure

with MongoClient("mongodb://127.0.0.1:27047/?directConnection=true", serverSelectionTimeoutMS=10000) as c:
    config = c.admin.command("getCmdLineOpts")["parsed"]
    if (c.admin.command("serverStatus")["pid"] != int(sys.argv[1])
            or Path(config["storage"]["dbPath"]).resolve() != Path(sys.argv[2]).resolve()
            or config.get("replication", {}).get("replSetName") != "pbdev"):
        sys.exit("Port 27047 belongs to another database.")
    try:
        c.admin.command("replSetGetStatus")
    except OperationFailure as exc:
        if exc.code != 94:
            raise
        c.admin.command("replSetInitiate", {"_id":"pbdev","members":[{"_id":0,"host":"127.0.0.1:27047"}]})
    for _ in range(60):
        if c.admin.command("hello")["isWritablePrimary"]:
            break
        time.sleep(0.5)
    else:
        sys.exit("Local replica set has no primary.")
'@ | & $python - $ownerId $storage
    if ($LASTEXITCODE) { throw 'Unable to verify the local MongoDB replica set.' }
    & $python -m backend.local_intake
} finally {
    Pop-Location
}

