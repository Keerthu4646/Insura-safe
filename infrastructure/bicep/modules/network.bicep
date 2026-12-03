param name string
param location string
param tags object
param cidr string = '10.40.0.0/16'

resource nsgs 'Microsoft.Network/networkSecurityGroups@2024-01-01' = [for s in ['aks', 'postgres', 'pe', 'apim']: {
  name: 'nsg-${name}-${s}'
  location: location
  tags: tags
}]

resource vnet 'Microsoft.Network/virtualNetworks@2024-01-01' = {
  name: 'vnet-${name}'
  location: location
  tags: tags
  properties: {
    addressSpace: { addressPrefixes: [cidr] }
    subnets: [
      { name: 'snet-aks', properties: { addressPrefix: cidrSubnet(cidr, 20, 0), networkSecurityGroup: { id: nsgs[0].id } } }
      {
        name: 'snet-postgres'
        properties: {
          addressPrefix: cidrSubnet(cidr, 24, 32)
          networkSecurityGroup: { id: nsgs[1].id }
          delegations: [{ name: 'pg', properties: { serviceName: 'Microsoft.DBforPostgreSQL/flexibleServers' } }]
        }
      }
      { name: 'snet-pe', properties: { addressPrefix: cidrSubnet(cidr, 24, 33), networkSecurityGroup: { id: nsgs[2].id } } }
      { name: 'snet-apim', properties: { addressPrefix: cidrSubnet(cidr, 24, 34), networkSecurityGroup: { id: nsgs[3].id } } }
    ]
  }
}

output vnetId string = vnet.id
output aksSubnetId string = vnet.properties.subnets[0].id
output postgresSubnetId string = vnet.properties.subnets[1].id
output peSubnetId string = vnet.properties.subnets[2].id
