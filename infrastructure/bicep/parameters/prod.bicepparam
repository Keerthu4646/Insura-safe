using '../main.bicep'
param env = 'prod'
param publicApiHost = 'api.insurasafe.example'
param postgresAdminPassword = readEnvironmentVariable('PG_ADMIN_PASSWORD')
param privateNetworking = true
param aksAuthorizedIpRanges = ['203.0.113.0/24'] // replace with CI / VPN egress CIDRs
