# Browser pilot on Azure Container Apps

The pilot is the site check from a boundary as one web page: draw a site, get the land left, a capacity with its
assumptions, what public maps do not know, and a boundary file the desktop program takes as it is.

You deploy it yourself, signed in to your own Azure account. Nothing here holds a credential.

## What it costs

Azure Container Apps (consumption plan) gives every subscription, each calendar month, 180,000 vCPU-seconds,
360,000 GiB-seconds and 2 million requests free. The settings below ask for half a vCPU and 1 GiB, at most one
replica, and none when nobody is using the page. Half a vCPU uses the vCPU grant up in 100 hours of active use a
month; the page sleeps the rest of the time. Beyond the grant the use is billed.

Check before deploying, on Azure's own pricing pages, because they change:

- the free grant above, for your subscription and region;
- the container registry: `az containerapp up --source` creates one, and a registry is billed separately;
- the Log Analytics workspace the environment creates: data kept there beyond its free amount is billed.

The pilot limits itself as well: one check at a time, 10 checks an hour for a visitor, 300 a day in all, and
boundaries up to 400 km².

## Try it on your own computer first

    docker build -f deploy/azure/Dockerfile -t bohemian-wind-pilot .
    docker run --rm -p 8080:8080 -e BW_PILOT_OFFLINE=1 bohemian-wind-pilot

Open http://localhost:8080/. With `BW_PILOT_OFFLINE=1` the map layers are invented and the ground is flat, so it
runs with no connection. Leave the variable out to ask OpenStreetMap and the terrain for real.

## Deploy

    az login
    az extension add --name containerapp --upgrade
    az group create --name bohemian-wind-pilot --location westeurope
    az containerapp up --name bohemian-wind-pilot --resource-group bohemian-wind-pilot \
        --source . --dockerfile deploy/azure/Dockerfile --ingress external --target-port 8080
    az containerapp update --name bohemian-wind-pilot --resource-group bohemian-wind-pilot \
        --cpu 0.5 --memory 1.0Gi --min-replicas 0 --max-replicas 1

Run the commands from the repository root. The second-to-last command prints the page's address.

Set a budget alert on the resource group (Cost Management, Budgets) so that a charge cannot arrive unnoticed.

## Take it down

    az group delete --name bohemian-wind-pilot

This removes the page, the registry and the logs.

## What the page sends where

The visitor's boundary goes to this service. The service asks OpenStreetMap's public servers for the buildings, main
roads, power lines, substations and protected areas in the box round it, and downloads terrain heights for it. The
map tiles in the browser come from OpenStreetMap. The service keeps no boundary, no result and no visitor log.

Results are developer-prepared screening estimates. Nothing here is an accredited or bankable assessment, and it must
not be used for financing decisions.
