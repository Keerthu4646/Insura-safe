param name string
param location string
param env string
param subnetId string
param logAnalyticsId string
param adminGroupObjectIds array
param authorizedIpRanges array
param acrId string
param tags object
param kubernetesVersion string = '1.31'

resource aks 'Microsoft.ContainerService/managedClusters@2024-09-01' = {
  name: 'aks-${name}'
  location: location
  tags: tags
  sku: { name: 'Base', tier: env == 'prod' ? 'Standard' : 'Free' }
  identity: { type: 'SystemAssigned' }
  properties: {
    kubernetesVersion: kubernetesVersion
    dnsPrefix: name
    enableRBAC: true
    disableLocalAccounts: true
    aadProfile: { managed: true, enableAzureRBAC: true, adminGroupObjectIDs: adminGroupObjectIds }
    oidcIssuerProfile: { enabled: true }
    securityProfile: { workloadIdentity: { enabled: true } }
    autoUpgradeProfile: { upgradeChannel: 'patch' }
    apiServerAccessProfile: empty(authorizedIpRanges) ? null : { authorizedIPRanges: authorizedIpRanges }
    networkProfile: {
      networkPlugin: 'azure'
      networkPluginMode: 'overlay'
      networkPolicy: 'cilium'
      networkDataplane: 'cilium'
      loadBalancerSku: 'standard'
    }
    agentPoolProfiles: [
      {
        name: 'system'
        mode: 'System'
        count: 2
        vmSize: 'Standard_D4ds_v5'
        osDiskType: 'Ephemeral'
        maxPods: 110
        vnetSubnetID: subnetId
        nodeTaints: ['CriticalAddonsOnly=true:NoSchedule']
        availabilityZones: env == 'prod' ? ['1', '2', '3'] : null
      }
      {
        name: 'apps'
        mode: 'User'
        enableAutoScaling: true
        minCount: env == 'prod' ? 3 : 1
        maxCount: env == 'prod' ? 12 : 3
        count: env == 'prod' ? 3 : 1
        vmSize: env == 'prod' ? 'Standard_D8ds_v5' : 'Standard_D4ds_v5'
        osDiskType: 'Ephemeral'
        maxPods: 110
        vnetSubnetID: subnetId
        nodeLabels: { workload: 'insurasafe' }
        enableEncryptionAtHost: env == 'prod'
        availabilityZones: env == 'prod' ? ['1', '2', '3'] : null
      }
    ]
    addonProfiles: {
      azureKeyvaultSecretsProvider: { enabled: true, config: { enableSecretRotation: 'true', rotationPollInterval: '5m' } }
      omsagent: { enabled: true, config: { logAnalyticsWorkspaceResourceID: logAnalyticsId, useAADAuth: 'true' } }
      azurepolicy: { enabled: true }
    }
    azureMonitorProfile: { metrics: { enabled: true } }
    ingressProfile: { webAppRouting: { enabled: true } }
  }
}

// AcrPull for the kubelet identity
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: last(split(acrId, '/'))
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acrId, aks.id, 'acrpull')
  scope: acr
  properties: {
    principalId: aks.properties.identityProfile.kubeletidentity.objectId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')
  }
}

output name string = aks.name
output oidcIssuerUrl string = aks.properties.oidcIssuerProfile.issuerURL
