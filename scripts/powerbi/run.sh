# 使い方: bash run.sh resume|nb|sm|rpt|pause  （Cloud Shell で。build.py と同じフォルダ）
WS=<WORKSPACE_ID>; LH=<LAKEHOUSE_ID>
F=https://api.fabric.microsoft.com; R="--resource=$F"; API=$F/v1/workspaces/$WS
CAP=/subscriptions/<SUBSCRIPTION_ID>/resourceGroups/rg-fabric-aozora/providers/Microsoft.Fabric/capacities/aozorapoetry
PBI=https://api.powerbi.com/v1.0/myorg/groups/$WS; PR="--resource=https://analysis.windows.net/powerbi/api"
capstate() { az resource show --ids $CAP --query properties.state -o tsv; }
lro() { # $1=method $2=url $3=body  → 202 なら Location を追って結果を出す
  OUT=$(az rest -m $1 -u "$2" $R ${3:+-b @$3} --verbose 2>&1)
  echo "$OUT" | grep -E "Response status|ERROR" | head -3
  LOC=$(echo "$OUT" | grep -oE "'Location': '[^']+'" | head -1 | sed -E "s/'Location': '([^']+)'/\1/")
  [ -z "$LOC" ] && return
  for i in $(seq 1 60); do
    S=$(az rest -m get -u "$LOC" $R --query status -o tsv 2>/dev/null)
    case $S in Succeeded|Failed|Completed|Cancelled) break;; esac; sleep 10
  done
  echo "lro=$S"; [ "$S" = Failed ] && az rest -m get -u "$LOC" $R --query error -o json | head -20
}
itemid() { az rest -m get -u "$API/items?type=$1" $R --query "value[?displayName=='$2'].id" -o tsv; }
case $1 in
resume) az rest -m post -u "https://management.azure.com$CAP/resume?api-version=2023-11-01" -o none
  for i in $(seq 1 20); do S=$(capstate); [ "$S" = Active ] && break; sleep 15; done; echo "cap=$S";;
pause) az rest -m post -u "https://management.azure.com$CAP/suspend?api-version=2023-11-01" -o none
  for i in $(seq 1 20); do S=$(capstate); [ "$S" = Paused ] && break; sleep 15; done; echo "cap=$S";;
nb) python3 build.py nb; NB=$(itemid Notebook 03_model_prep)
  if [ -z "$NB" ]; then lro post "$API/notebooks" nb3body.json; sleep 5; NB=$(itemid Notebook 03_model_prep)
  else python3 -c "import json;d=json.load(open('nb3body.json'));json.dump({'definition':d['definition']},open('nb3upd.json','w'))"; lro post "$API/notebooks/$NB/updateDefinition" nb3upd.json; fi
  echo "nb=$NB"; az rest -m post -u "$API/items/$NB/jobs/instances?jobType=RunNotebook" $R -o none
  for i in $(seq 1 60); do S=$(az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "value[-1].status" -o tsv); case $S in Completed|Failed|Cancelled) break;; esac; sleep 20; done
  az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "value[-1].{status:status,err:failureReason.message}" -o yaml;;
sm) L=$(az rest -m get -u "$API/lakehouses/$LH" $R --query "properties.sqlEndpointProperties.[connectionString,id]" -o tsv)
  set -- $L; echo "sql=$1 ep=$2"; python3 build.py sm "$1" "$2"; SM=$(itemid SemanticModel sm_aozora)
  if [ -z "$SM" ]; then lro post "$API/semanticModels" smbody.json; sleep 5; SM=$(itemid SemanticModel sm_aozora)
  else python3 -c "import json;d=json.load(open('smbody.json'));json.dump({'definition':d['definition']},open('smupd.json','w'))"; lro post "$API/semanticModels/$SM/updateDefinition?updateMetadata=False" smupd.json; fi
  echo "sm=$SM"; [ -z "$SM" ] && exit 1
  az rest -m post -u "$PBI/datasets/$SM/refreshes" $PR -b '{"type":"full"}' -o none --verbose 2>&1 | grep -E "Response status|ERROR"
  for i in $(seq 1 30); do S=$(az rest -m get -u "$PBI/datasets/$SM/refreshes?\$top=1" $PR --query "value[0].status" -o tsv); [ "$S" != Unknown ] && break; sleep 10; done
  az rest -m get -u "$PBI/datasets/$SM/refreshes?\$top=1" $PR --query "value[0].{status:status,err:serviceExceptionJson}" -o yaml
  echo "{\"queries\":[{\"query\":\"EVALUATE SUMMARIZECOLUMNS(m_form[form], m_season[season], \\\"rate\\\", [千字あたり季節語], \\\"hits\\\", [季節語数])\"}]}" > q.json
  az rest -m post -u "$PBI/datasets/$SM/executeQueries" $PR -b @q.json --query "results[0].tables[0].rows" -o json | python3 -c "import json,sys;[print(list(r.values())) for r in json.load(sys.stdin)]";;
rpt) SM=$(itemid SemanticModel sm_aozora); python3 build.py rpt $SM; RP=$(itemid Report rpt_aozora_seasons)
  if [ -z "$RP" ]; then lro post "$API/reports" rptbody.json; sleep 5; RP=$(itemid Report rpt_aozora_seasons)
  else python3 -c "import json;d=json.load(open('rptbody.json'));json.dump({'definition':d['definition']},open('rptupd.json','w'))"; lro post "$API/reports/$RP/updateDefinition" rptupd.json; fi
  echo "rpt=$RP";;
nb4) python3 build.py nb4; NB=$(itemid Notebook 04_morph)
  if [ -z "$NB" ]; then lro post "$API/notebooks" nb4body.json; sleep 5; NB=$(itemid Notebook 04_morph)
  else python3 -c "import json;d=json.load(open('nb4body.json'));json.dump({'definition':d['definition']},open('nb4upd.json','w'))"; lro post "$API/notebooks/$NB/updateDefinition" nb4upd.json; fi
  echo "nb=$NB"; az rest -m post -u "$API/items/$NB/jobs/instances?jobType=RunNotebook" $R -o none
  for i in $(seq 1 90); do S=$(az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "value[-1].status" -o tsv); case $S in Completed|Failed|Cancelled) break;; esac; sleep 20; done
  az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "value[-1].{status:status,err:failureReason.message}" -o yaml;;
nb1all) python3 build.py nb1all; NB=$(itemid Notebook 01b_ingest_all)
  if [ -z "$NB" ]; then lro post "$API/notebooks" nb1allbody.json; sleep 5; NB=$(itemid Notebook 01b_ingest_all)
  else python3 -c "import json;d=json.load(open('nb1allbody.json'));json.dump({'definition':d['definition']},open('nb1allupd.json','w'))"; lro post "$API/notebooks/$NB/updateDefinition" nb1allupd.json; fi
  echo "nb=$NB"; az rest -m post -u "$API/items/$NB/jobs/instances?jobType=RunNotebook" $R -o none --verbose 2>&1 | grep -E "Response status|ERROR"
  sleep 60; az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "value[-1].{status:status,start:startTimeUtc}" -o yaml;;
status1all) NB=$(itemid Notebook 01b_ingest_all); az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "sort_by(value,&startTimeUtc)[-1].{status:status,start:startTimeUtc,end:endTimeUtc,err:failureReason.message}" -o yaml; echo "cap=$(capstate)";;
nb5) python3 build.py nb5; NB=$(itemid Notebook 05_all_analysis)
  if [ -z "$NB" ]; then lro post "$API/notebooks" nb5body.json; sleep 5; NB=$(itemid Notebook 05_all_analysis)
  else python3 -c "import json;d=json.load(open('nb5body.json'));json.dump({'definition':d['definition']},open('nb5upd.json','w'))"; lro post "$API/notebooks/$NB/updateDefinition" nb5upd.json; fi
  echo "nb=$NB"; az rest -m post -u "$API/items/$NB/jobs/instances?jobType=RunNotebook" $R -o none
  for i in $(seq 1 120); do S=$(az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "sort_by(value,&startTimeUtc)[-1].status" -o tsv); case $S in Completed|Failed|Cancelled) break;; esac; sleep 30; done
  az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "sort_by(value,&startTimeUtc)[-1].{status:status,start:startTimeUtc,end:endTimeUtc,err:failureReason.message}" -o yaml;;
prog) WS2=<WORKSPACE_ID>; LH2=<LAKEHOUSE_ID>
  az rest -m get -u "https://onelake.dfs.fabric.microsoft.com/$WS2/$LH2/Files/ingest_progress.json" --resource=https://storage.azure.com 2>&1 | head -5; echo; NB=$(itemid Notebook 01b_ingest_all); az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "sort_by(value,&startTimeUtc)[-1].{status:status,start:startTimeUtc,err:failureReason.message}" -o yaml; echo "cap=$(capstate)";;
sched) NB=$(itemid Notebook 01b_ingest_all); END=$(date -u -d "+5 hours 30 minutes" +%Y-%m-%dT%H:%M:%S); START=$(date -u -d "+50 minutes" +%Y-%m-%dT%H:%M:%S)
  echo "{\"enabled\":true,\"configuration\":{\"type\":\"Cron\",\"interval\":60,\"startDateTime\":\"$START\",\"endDateTime\":\"$END\",\"localTimeZoneId\":\"UTC\"}}" > sched.json; cat sched.json
  az rest -m post -u "$API/items/$NB/jobs/RunNotebook/schedules" $R -b @sched.json -o json --verbose 2>&1 | grep -E "Response status|ERROR|\"id\"" | head -5;;
unsched) NB=$(itemid Notebook 01b_ingest_all); for id in $(az rest -m get -u "$API/items/$NB/jobs/RunNotebook/schedules" $R --query "value[].id" -o tsv); do az rest -m delete -u "$API/items/$NB/jobs/RunNotebook/schedules/$id" $R -o none && echo "deleted $id"; done;;
nb6) python3 build.py nb6; NB=$(itemid Notebook 06_summary_all)
  if [ -z "$NB" ]; then lro post "$API/notebooks" nb6body.json; sleep 5; NB=$(itemid Notebook 06_summary_all)
  else python3 -c "import json;d=json.load(open('nb6body.json'));json.dump({'definition':d['definition']},open('nb6upd.json','w'))"; lro post "$API/notebooks/$NB/updateDefinition" nb6upd.json; fi
  az rest -m post -u "$API/items/$NB/jobs/instances?jobType=RunNotebook" $R -o none
  for i in $(seq 1 60); do S=$(az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "sort_by(value,&startTimeUtc)[-1].status" -o tsv); case $S in Completed|Failed|Cancelled) break;; esac; sleep 15; done; echo "nb6=$S"
  az rest -m get -u "https://onelake.dfs.fabric.microsoft.com/<WORKSPACE_ID>/<LAKEHOUSE_ID>/Files/summary_all.json" --resource=https://storage.azure.com -o json > summary_all.json 2>/dev/null; ls -la summary_all.json; gzip -c summary_all.json | base64 -w0 > s.b64; wc -c s.b64;;
nb7) python3 build.py nb7; NB=$(itemid Notebook 07_model_all)
  if [ -z "$NB" ]; then lro post "$API/notebooks" nb7body.json; sleep 5; NB=$(itemid Notebook 07_model_all)
  else python3 -c "import json;d=json.load(open('nb7body.json'));json.dump({'definition':d['definition']},open('nb7upd.json','w'))"; lro post "$API/notebooks/$NB/updateDefinition" nb7upd.json; fi
  az rest -m post -u "$API/items/$NB/jobs/instances?jobType=RunNotebook" $R -o none
  for i in $(seq 1 60); do S=$(az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "sort_by(value,&startTimeUtc)[-1].status" -o tsv); case $S in Completed|Failed|Cancelled) break;; esac; sleep 15; done; echo "nb7=$S";;
refresh) SM=$(itemid SemanticModel sm_aozora); az rest -m post -u "$PBI/datasets/$SM/refreshes" $PR -b '{"type":"full"}' -o none; sleep 45; az rest -m get -u "$PBI/datasets/$SM/refreshes?\$top=1" $PR --query "value[0].status" -o tsv;;
nb8) python3 build.py nb8; NB=$(itemid Notebook 08_era)
  if [ -z "$NB" ]; then lro post "$API/notebooks" nb8body.json; sleep 5; NB=$(itemid Notebook 08_era)
  else python3 -c "import json;d=json.load(open('nb8body.json'));json.dump({'definition':d['definition']},open('nb8upd.json','w'))"; lro post "$API/notebooks/$NB/updateDefinition" nb8upd.json; fi
  az rest -m post -u "$API/items/$NB/jobs/instances?jobType=RunNotebook" $R -o none
  for i in $(seq 1 60); do S=$(az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "sort_by(value,&startTimeUtc)[-1].status" -o tsv); case $S in Completed|Failed|Cancelled) break;; esac; sleep 15; done; echo "nb8=$S"
  az rest -m get -u "https://onelake.dfs.fabric.microsoft.com/<WORKSPACE_ID>/<LAKEHOUSE_ID>/Files/era_summary.json" --resource=https://storage.azure.com -o json > era_summary.json 2>/dev/null; ls -la era_summary.json;;
get9) az rest -m get -u "https://onelake.dfs.fabric.microsoft.com/<WORKSPACE_ID>/<LAKEHOUSE_ID>/Files/extra_summary.json" --resource=https://storage.azure.com -o json > extra_summary.json 2>/dev/null; ls -la extra_summary.json; python3 an4.py > an4.txt; wc -l an4.txt;;
nb9) python3 build.py nb9; NB=$(itemid Notebook 09_extra)
  if [ -z "$NB" ]; then lro post "$API/notebooks" nb9body.json; sleep 5; NB=$(itemid Notebook 09_extra)
  else python3 -c "import json;d=json.load(open('nb9body.json'));json.dump({'definition':d['definition']},open('nb9upd.json','w'))"; lro post "$API/notebooks/$NB/updateDefinition" nb9upd.json; fi
  az rest -m post -u "$API/items/$NB/jobs/instances?jobType=RunNotebook" $R -o none
  for i in $(seq 1 240); do S=$(az rest -m get -u "$API/items/$NB/jobs/instances" $R --query "sort_by(value,&startTimeUtc)[-1].status" -o tsv); case $S in Completed|Failed|Cancelled) break;; esac; sleep 15; done; echo "nb9=$S"
  az rest -m get -u "https://onelake.dfs.fabric.microsoft.com/<WORKSPACE_ID>/<LAKEHOUSE_ID>/Files/era_summary.json" --resource=https://storage.azure.com -o json > era_summary.json 2>/dev/null; ls -la era_summary.json;;
get4) az rest -m get -u "https://onelake.dfs.fabric.microsoft.com/<WORKSPACE_ID>/<LAKEHOUSE_ID>/Files/method_summary.json" --resource=https://storage.azure.com -o json > method_summary.json 2>/dev/null; cat method_summary.json;;
esac
echo "DONE_$1"
