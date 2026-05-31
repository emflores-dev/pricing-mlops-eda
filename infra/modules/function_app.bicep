// function_app.bicep — Azure Functions app (Flex Consumption plan).
// System-assigned Managed Identity for all outbound auth.

@description('Function App name')
param functionAppName string

@description('App Service Plan name')
param appServicePlanName string

@description('Azure region')
param location string

@description('Tags applied to all resources')
param tags object

@description('Log Analytics workspace resource ID for diagnostic settings')
param logAnalyticsId string

@description('Application Insights connection string')
param appInsightsConnectionString string

@description('ADLS account name')
param adlsAccountName string

@description('Audit DB server FQDN')
param auditDbServer string

@description('Key Vault URI')
param keyVaultUri string

@description('Azure environment name')
param environment string

@description('Storage account name used by the Functions runtime')
param runtimeStorageAccountName string

resource appServicePlan 'Microsoft.Web/serverfarms@2023-01-01' = {
  name: appServicePlanName
  location: location
  tags: tags
  sku: {
    name: 'FC1'       // Flex Consumption
    tier: 'FlexConsumption'
  }
  properties: {
    reserved: false
  }
}

resource functionApp 'Microsoft.Web/sites@2023-01-01' = {
  name: functionAppName
  location: location
  tags: tags
  kind: 'functionapp'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: appServicePlan.id
    httpsOnly: true
    siteConfig: {
      pythonVersion: '3.11'
      appSettings: [
        { name: 'FUNCTIONS_EXTENSION_VERSION', value: '~4' }
        { name: 'FUNCTIONS_WORKER_RUNTIME', value: 'python' }
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
        { name: 'AzureWebJobsStorage__accountName', value: runtimeStorageAccountName }
        { name: 'AzureWebJobsStorage__credential', value: 'managedidentity' }
        { name: 'ADLS_ACCOUNT_NAME', value: adlsAccountName }
        { name: 'AUDIT_DB_SERVER', value: auditDbServer }
        { name: 'KEY_VAULT_URL', value: keyVaultUri }
        { name: 'ENVIRONMENT', value: environment }
      ]
    }
  }
}

resource diagnosticSettings 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'diag-${functionAppName}'
  scope: functionApp
  properties: {
    workspaceId: logAnalyticsId
    logs: [
      { category: 'FunctionAppLogs', enabled: true }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}

output functionAppId string = functionApp.id
output functionAppName string = functionApp.name
output functionAppPrincipalId string = functionApp.identity.principalId
output functionAppHostname string = functionApp.properties.defaultHostName
