// sql_database.bicep — Azure SQL Database (Serverless tier with auto-pause).
// One resource type: Microsoft.Sql/servers/databases.

@description('SQL Server name (parent resource)')
param serverName string

@description('Database name')
param databaseName string

@description('Azure region')
param location string

@description('Tags applied to all resources')
param tags object

@description('Log Analytics workspace resource ID for diagnostic settings')
param logAnalyticsId string

@description('Max vCores for Serverless tier')
param maxVCores int = 4

@description('Min vCores (Serverless auto-scaling floor)')
param minVCores int = 1

@description('Auto-pause delay in minutes (-1 = disabled)')
param autoPauseDelayMinutes int = 60

resource sqlServer 'Microsoft.Sql/servers@2023-05-01-preview' existing = {
  name: serverName
}

resource database 'Microsoft.Sql/servers/databases@2023-05-01-preview' = {
  parent: sqlServer
  name: databaseName
  location: location
  tags: tags
  sku: {
    name: 'GP_S_Gen5'
    tier: 'GeneralPurpose'
    family: 'Gen5'
    capacity: maxVCores
  }
  properties: {
    autoPauseDelay: autoPauseDelayMinutes
    minCapacity: json(string(minVCores))
    collation: 'SQL_Latin1_General_CP1_CI_AS'
    zoneRedundant: false
    readScale: 'Disabled'
    requestedBackupStorageRedundancy: 'Local'
  }
}

resource diagnosticSettings 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'diag-${databaseName}'
  scope: database
  properties: {
    workspaceId: logAnalyticsId
    logs: [
      { category: 'SQLInsights', enabled: true }
      { category: 'AutomaticTuning', enabled: true }
      { category: 'QueryStoreRuntimeStatistics', enabled: true }
      { category: 'Errors', enabled: true }
      { category: 'DatabaseWaitStatistics', enabled: true }
      { category: 'Timeouts', enabled: true }
      { category: 'Blocks', enabled: true }
      { category: 'Deadlocks', enabled: true }
    ]
    metrics: [
      { category: 'Basic', enabled: true }
    ]
  }
}

output databaseId string = database.id
output databaseName string = database.name
