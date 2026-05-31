// main.bicep — Pricing Intelligence MLOps Platform composition root.
// All environment differences are parameter values, not structural variations.

targetScope = 'resourceGroup'

@description('Environment: dev | staging | prod')
param environment string

@description('Azure region')
param location string = 'eastus2'

@description('AAD tenant ID')
param aadTenantId string

@description('AAD object ID of the SQL administrator group')
param aadAdminObjectId string

@description('AAD login name for the SQL administrator group')
param aadAdminLogin string

@description('Allowed IP ranges for SQL and Storage firewalls')
param allowedIpRanges array = []

@description('Cost center tag value')
param costCenter string = 'pricing-mlops'

var tags = {
  environment: environment
  workload: 'pricing-mlops'
  cost_center: costCenter
}

// ─── Naming ───────────────────────────────────────────────────────────────────
module naming 'modules/naming.bicep' = {
  name: 'naming'
  params: {
    environment: environment
    location: location
  }
}

// ─── Log Analytics + App Insights ─────────────────────────────────────────────
module observability 'modules/log_analytics.bicep' = {
  name: 'observability'
  params: {
    workspaceName: naming.outputs.logAnalyticsName
    appInsightsName: naming.outputs.appInsightsName
    location: location
    tags: tags
  }
}

// ─── Storage (ADLS Gen2) ──────────────────────────────────────────────────────
module storage 'modules/storage.bicep' = {
  name: 'storage'
  params: {
    storageAccountName: naming.outputs.storageAccountName
    location: location
    tags: tags
    logAnalyticsId: observability.outputs.logAnalyticsId
    allowedIpRanges: allowedIpRanges
  }
}

// ─── Key Vault ────────────────────────────────────────────────────────────────
module keyVault 'modules/key_vault.bicep' = {
  name: 'keyVault'
  params: {
    keyVaultName: naming.outputs.keyVaultName
    location: location
    tags: tags
    logAnalyticsId: observability.outputs.logAnalyticsId
    aadTenantId: aadTenantId
    readerPrincipalIds: [functionApp.outputs.functionAppPrincipalId]
  }
}

// ─── SQL: Source DB ──────────────────────────────────────────────────────────
module sqlServerSource 'modules/sql_server.bicep' = {
  name: 'sqlServerSource'
  params: {
    serverName: naming.outputs.sqlServerSourceName
    location: location
    tags: tags
    aadAdminObjectId: aadAdminObjectId
    aadAdminLogin: aadAdminLogin
    aadTenantId: aadTenantId
    allowedIpRanges: allowedIpRanges
  }
}

module sqlDbSource 'modules/sql_database.bicep' = {
  name: 'sqlDbSource'
  params: {
    serverName: sqlServerSource.outputs.sqlServerName
    databaseName: 'pricing_source_db'
    location: location
    tags: tags
    logAnalyticsId: observability.outputs.logAnalyticsId
  }
}

// ─── SQL: Audit DB ───────────────────────────────────────────────────────────
module sqlServerAudit 'modules/sql_server.bicep' = {
  name: 'sqlServerAudit'
  params: {
    serverName: naming.outputs.sqlServerAuditName
    location: location
    tags: tags
    aadAdminObjectId: aadAdminObjectId
    aadAdminLogin: aadAdminLogin
    aadTenantId: aadTenantId
    allowedIpRanges: allowedIpRanges
  }
}

module sqlDbAudit 'modules/sql_database.bicep' = {
  name: 'sqlDbAudit'
  params: {
    serverName: sqlServerAudit.outputs.sqlServerName
    databaseName: 'pricing_audit_db'
    location: location
    tags: tags
    logAnalyticsId: observability.outputs.logAnalyticsId
  }
}

// ─── Function App ─────────────────────────────────────────────────────────────
module functionApp 'modules/function_app.bicep' = {
  name: 'functionApp'
  params: {
    functionAppName: naming.outputs.functionAppName
    appServicePlanName: naming.outputs.appServicePlanName
    location: location
    tags: tags
    logAnalyticsId: observability.outputs.logAnalyticsId
    appInsightsConnectionString: observability.outputs.appInsightsConnectionString
    adlsAccountName: storage.outputs.storageAccountName
    auditDbServer: sqlServerAudit.outputs.sqlServerFqdn
    keyVaultUri: keyVault.outputs.keyVaultUri
    environment: environment
    runtimeStorageAccountName: storage.outputs.storageAccountName
  }
}

// ─── Outputs ─────────────────────────────────────────────────────────────────
output adlsAccountName string = storage.outputs.storageAccountName
output keyVaultUri string = keyVault.outputs.keyVaultUri
output functionAppHostname string = functionApp.outputs.functionAppHostname
output sourceDbServer string = sqlServerSource.outputs.sqlServerFqdn
output auditDbServer string = sqlServerAudit.outputs.sqlServerFqdn
output logAnalyticsId string = observability.outputs.logAnalyticsId
