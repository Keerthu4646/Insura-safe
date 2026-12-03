param name string
param location string
param openAiLocation string
param env string
param privateNetworking bool
param tags object

var suffix = uniqueString(resourceGroup().id)

resource openai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: 'aif-${name}-${suffix}'
  location: openAiLocation
  kind: 'OpenAI'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  tags: tags
  properties: {
    customSubDomainName: 'aif-${name}-${suffix}'
    disableLocalAuth: true
    publicNetworkAccess: privateNetworking ? 'Disabled' : 'Enabled'
  }
}

resource chat 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openai
  name: 'chat'
  sku: { name: 'GlobalStandard', capacity: env == 'prod' ? 150 : 50 }
  properties: {
    model: { format: 'OpenAI', name: env == 'prod' ? 'gpt-4o' : 'gpt-4o-mini', version: env == 'prod' ? '2024-11-20' : '2024-07-18' }
    raiPolicyName: 'Microsoft.DefaultV2'
  }
}

resource embeddings 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openai
  name: 'embeddings'
  sku: { name: 'Standard', capacity: env == 'prod' ? 350 : 120 }
  properties: { model: { format: 'OpenAI', name: 'text-embedding-3-small', version: '1' } }
  dependsOn: [chat]
}

resource safety 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: 'cs-${name}-${suffix}'
  location: location
  kind: 'ContentSafety'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  tags: tags
  properties: {
    customSubDomainName: 'cs-${name}-${suffix}'
    disableLocalAuth: true
    publicNetworkAccess: privateNetworking ? 'Disabled' : 'Enabled'
  }
}

output openAiName string = openai.name
output openAiEndpoint string = openai.properties.endpoint
output contentSafetyName string = safety.name
output contentSafetyEndpoint string = safety.properties.endpoint
