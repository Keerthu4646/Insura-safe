param name string
param location string
param env string
@allowed(['servicebus', 'kafka'])
param driver string
param topics array
@description('consumer service -> list of topics')
param subscriptions object
param tags object

var pairs = flatten(map(items(subscriptions), s => map(s.value, t => { svc: s.key, topic: t })))

resource sb 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = if (driver == 'servicebus') {
  name: 'sb-${name}-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: { name: env == 'prod' ? 'Premium' : 'Standard', tier: env == 'prod' ? 'Premium' : 'Standard', capacity: env == 'prod' ? 1 : null }
  identity: { type: 'SystemAssigned' }
  properties: { disableLocalAuth: true, minimumTlsVersion: '1.2' }
}

resource sbTopics 'Microsoft.ServiceBus/namespaces/topics@2022-10-01-preview' = [for t in topics: if (driver == 'servicebus') {
  parent: sb
  name: t
  properties: {
    defaultMessageTimeToLive: 'P14D'
    requiresDuplicateDetection: true
    duplicateDetectionHistoryTimeWindow: 'PT10M'
    supportOrdering: true
  }
}]

resource sbSubs 'Microsoft.ServiceBus/namespaces/topics/subscriptions@2022-10-01-preview' = [for p in pairs: if (driver == 'servicebus') {
  name: '${sb.name}/${p.topic}/${p.svc}'
  properties: { maxDeliveryCount: 10, lockDuration: 'PT1M', deadLetteringOnMessageExpiration: true }
  dependsOn: [sbTopics]
}]

resource evh 'Microsoft.EventHub/namespaces@2024-01-01' = if (driver == 'kafka') {
  name: 'evh-${name}-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: { name: 'Standard', tier: 'Standard', capacity: env == 'prod' ? 2 : 1 }
  properties: { kafkaEnabled: true, minimumTlsVersion: '1.2', disableLocalAuth: false }
}

resource hubs 'Microsoft.EventHub/namespaces/eventhubs@2024-01-01' = [for t in topics: if (driver == 'kafka') {
  parent: evh
  name: t
  properties: { partitionCount: 4, messageRetentionInDays: 7 }
}]

resource groups 'Microsoft.EventHub/namespaces/eventhubs/consumergroups@2024-01-01' = [for p in pairs: if (driver == 'kafka') {
  name: '${evh.name}/${p.topic}/${p.svc}'
  dependsOn: [hubs]
}]

output serviceBusName string = driver == 'servicebus' ? sb.name : ''
output fqdn string = driver == 'servicebus' ? '${sb.name}.servicebus.windows.net' : '${evh.name}.servicebus.windows.net:9093'
