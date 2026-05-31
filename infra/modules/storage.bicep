// storage.bicep — Azure Data Lake Storage Gen2 (ADLS).
// One resource type only: Microsoft.Storage/storageAccounts with HNS enabled.

@description('Storage account name (max 24 chars, lowercase, no hyphens)')
param storageAccountName string

@description('Azure region')
param location string

@description('Tags applied to all resources')
param tags object

@description('Log Analytics workspace resource ID for diagnostic settings')
param logAnalyticsId string

@description('Allowed IP ranges for the storage firewall (CIDR notation)')
param allowedIpRanges array = []

var containers = [
  'input'
  'curated'
  'handoff'
  'model-output-snapshot'
  'baselines'
  'data-docs'
]

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-01-01' = {
  name: storageAccountName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    isHnsEnabled: true                     // ADLS Gen2
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    publicNetworkAccess: 'Enabled'          // Explicit — compensating controls via firewall
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
      ipRules: [for ipRange in allowedIpRanges: {
        value: ipRange
        action: 'Allow'
      }]
      virtualNetworkRules: []              // No VNet integration in this phase
    }
    encryption: {
      services: {
        blob: { enabled: true }
        file: { enabled: true }
      }
      keySource: 'Microsoft.Storage'
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-01-01' = {
  parent: storageAccount
  name: 'default'
}

resource blobContainers 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = [
  for container in containers: {
    parent: blobService
    name: container
    properties: {
      publicAccess: 'None'
    }
  }
]

resource diagnosticSettings 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'diag-${storageAccountName}'
  scope: storageAccount
  properties: {
    workspaceId: logAnalyticsId
    metrics: [
      { category: 'Transaction', enabled: true }
      { category: 'Capacity', enabled: true }
    ]
  }
}

output storageAccountId string = storageAccount.id
output storageAccountName string = storageAccount.name
output primaryEndpointDfs string = storageAccount.properties.primaryEndpoints.dfs
