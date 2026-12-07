WS=<WORKSPACE_ID>
PL=<PIPELINE_ID>
R=--resource=https://api.fabric.microsoft.com
CAP=/subscriptions/<SUBSCRIPTION_ID>/resourceGroups/rg-fabric-aozora/providers/Microsoft.Fabric/capacities/aozorapoetry
for i in $(seq 1 80); do
  S=$(az rest -m get -u "https://api.fabric.microsoft.com/v1/workspaces/$WS/items/$PL/jobs/instances" $R --query "value[0].status" -o tsv)
  case $S in Completed|Failed|Cancelled|Deduped) break;; esac; sleep 30
done
clear
az rest -m get -u "https://api.fabric.microsoft.com/v1/workspaces/$WS/items/$PL/jobs/instances" $R --query "value[0].{status:status,start:startTimeUtc,end:endTimeUtc,err:failureReason.message}" -o yaml
echo POLL_DONE
