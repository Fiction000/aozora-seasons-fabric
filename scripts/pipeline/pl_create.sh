WS=<WORKSPACE_ID>
API=https://api.fabric.microsoft.com/v1/workspaces/$WS
R=--resource=https://api.fabric.microsoft.com
NB1=$(az rest -m get -u "$API/items?type=Notebook" $R --query "value[?displayName=='01_ingest'].id" -o tsv)
NB2=$(az rest -m get -u "$API/items?type=Notebook" $R --query "value[?displayName=='02_silver_gold'].id" -o tsv)
echo "nb1=$NB1 nb2=$NB2"
cat > pl.json <<JSON
{"properties":{"description":"青空文庫の詩歌を取り込み、silver/gold を作り直す","activities":[
 {"name":"取り込み_bronze","type":"TridentNotebook","dependsOn":[],"policy":{"timeout":"0.02:00:00","retry":1,"retryIntervalInSeconds":60},
  "typeProperties":{"notebookId":"$NB1","workspaceId":"$WS"}},
 {"name":"整形と集計_silver_gold","type":"TridentNotebook","dependsOn":[{"activity":"取り込み_bronze","dependencyConditions":["Succeeded"]}],"policy":{"timeout":"0.01:00:00","retry":0},
  "typeProperties":{"notebookId":"$NB2","workspaceId":"$WS"}}
]}}
JSON
python3 -c "
import json,base64
p=base64.b64encode(open('pl.json','rb').read()).decode()
json.dump({'displayName':'pl_aozora_refresh','description':'青空文庫の詩歌の取り込みと集計','definition':{'parts':[{'path':'pipeline-content.json','payload':p,'payloadType':'InlineBase64'}]}},open('plbody.json','w'),ensure_ascii=False)"
az rest -m post -u "$API/dataPipelines" $R -b @plbody.json -o none --verbose 2>&1 | grep -E "Response status|ERROR"
sleep 10
az rest -m get -u "$API/items" $R --query "value[].{n:displayName,t:type,id:id}" -o table
echo PL_DONE
