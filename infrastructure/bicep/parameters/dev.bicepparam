using '../main.bicep'
param env = 'dev'
param publicApiHost = 'api.dev.insurasafe.example'
param postgresAdminPassword = readEnvironmentVariable('PG_ADMIN_PASSWORD')
param privateNetworking = false
