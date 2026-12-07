WS=<WORKSPACE_ID>; SM=<SEMANTIC_MODEL_ID>
python3 - "$1" > q.json <<'PY'
import json,sys;print(json.dumps({"queries":[{"query":sys.argv[1]}]},ensure_ascii=False))
PY
az rest -m post -u https://api.powerbi.com/v1.0/myorg/groups/$WS/datasets/$SM/executeQueries --resource=https://analysis.windows.net/powerbi/api -b @q.json --query "results[0].tables[0].rows" -o json | python3 -c "import json,sys;[print(list(r.values())) for r in json.load(sys.stdin)]" 
