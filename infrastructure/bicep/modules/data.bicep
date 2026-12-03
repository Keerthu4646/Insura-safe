param name string
param location string
param env string
param postgresSubnetId string
param vnetId string
param peSubnetId string
@secure()
param adminPassword string
param databases array
param tags object

resource dns 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: '${name}.postgres.database.azure.com'
  location: 'global'
  tags: tags
}

resource dnsLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: dns
  name: 'pg-link'
  location: 'global'
  properties: { virtualNetwork: { id: vnetId }, registrationEnabled: false }
}

resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: 'psql-${name}-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: env == 'prod' ? { name: 'Standard_D4ds_v5', tier: 'GeneralPurpose' } : { name: 'Standard_B2ms', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: 'insurasafe_admin'
    administratorLoginPassword: adminPassword
    storage: { storageSizeGB: env == 'prod' ? 256 : 32, autoGrow: 'Enabled' }
    backup: { backupRetentionDays: env == 'prod' ? 35 : 7, geoRedundantBackup: env == 'prod' ? 'Enabled' : 'Disabled' }
    highAvailability: { mode: env == 'prod' ? 'ZoneRedundant' : 'Disabled' }
    network: { delegatedSubnetResourceId: postgresSubnetId, privateDnsZoneArmResourceId: dns.id, publicNetworkAccess: 'Disabled' }
    authConfig: { activeDirectoryAuth: 'Enabled', passwordAuth: 'Enabled' }
  }
  dependsOn: [dnsLink]
}

resource ext 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = {
  parent: pg
  name: 'azure.extensions'
  properties: { value: 'VECTOR,PGCRYPTO,CITEXT,PG_TRGM,UUID-OSSP', source: 'user-override' }
}

@batchSize(1)
resource dbs 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = [for d in databases: {
  parent: pg
  name: d
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
  dependsOn: [ext]
}]

resource redis 'Microsoft.Cache/redis@2024-03-01' = {
  name: 'redis-${name}-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  properties: {
    sku: env == 'prod' ? { name: 'Premium', family: 'P', capacity: 1 } : { name: 'Basic', family: 'C', capacity: 1 }
    enableNonSslPort: false
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Disabled'
  }
}

resource redisDns 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: 'privatelink.redis.cache.windows.net'
  location: 'global'
  tags: tags
}

resource redisDnsLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: redisDns
  name: 'redis-link'
  location: 'global'
  properties: { virtualNetwork: { id: vnetId }, registrationEnabled: false }
}

resource redisPe 'Microsoft.Network/privateEndpoints@2024-01-01' = {
  name: 'pe-redis-${name}'
  location: location
  tags: tags
  properties: {
    subnet: { id: peSubnetId }
    privateLinkServiceConnections: [{ name: 'redis', properties: { privateLinkServiceId: redis.id, groupIds: ['redisCache'] } }]
  }
}

resource redisPeDns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-01-01' = {
  parent: redisPe
  name: 'default'
  properties: { privateDnsZoneConfigs: [{ name: 'redis', properties: { privateDnsZoneId: redisDns.id } }] }
}

output postgresFqdn string = pg.properties.fullyQualifiedDomainName
output redisHost string = redis.properties.hostName
