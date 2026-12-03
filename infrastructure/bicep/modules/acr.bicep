param name string
param location string
param env string
param privateNetworking bool
param tags object

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: take('acr${replace(name, '-', '')}${uniqueString(resourceGroup().id)}', 50)
  location: location
  sku: { name: env == 'prod' ? 'Premium' : 'Standard' }
  tags: tags
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: privateNetworking ? 'Disabled' : 'Enabled'
  }
}

output acrId string = acr.id
output loginServer string = acr.properties.loginServer
