// key_vault.bicep — Azure Key Vault (Standard tier).
// All service-to-service secrets stored here; no connection strings in code.

@description('Key Vault name')
param keyVaultName string

@description('Azure region')
param location string

@description('Tags applied to all resources')
param tags object

@description('Log Analytics workspace resource ID for diagnostic settings')
param logAnalyticsId string

@description('AAD tenant ID')
param aadTenantId string

@description('Principal IDs that need read access to secrets (Managed Identities)')
param readerPrincipalIds array = []

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  tags: tags
  properties: {
    sku: {
      family: 'A'
      name: 'standard'
    }
    tenantId: aadTenantId
    enableRbacAuthorization: true           // RBAC over access policies
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
    enablePurgeProtection: true
    publicNetworkAccess: 'Enabled'          // Explicit — compensating controls via firewall
    networkAcls: {
      defaultAction: 'Allow'               // Allow from Azure services; tighten in prod
      bypass: 'AzureServices'
    }
  }
}

// Grant Key Vault Secrets User role to each reader principal
resource secretUserRoleAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for principalId in readerPrincipalIds: {
    name: guid(keyVault.id, principalId, '4633458b-17de-408a-b874-0445c86b69e6')
    scope: keyVault
    properties: {
      roleDefinitionId: subscriptionResourceId(
        'Microsoft.Authorization/roleDefinitions',
        '4633458b-17de-408a-b874-0445c86b69e6'  // Key Vault Secrets User
      )
      principalId: principalId
      principalType: 'ServicePrincipal'
    }
  }
]

resource diagnosticSettings 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'diag-${keyVaultName}'
  scope: keyVault
  properties: {
    workspaceId: logAnalyticsId
    logs: [
      { category: 'AuditEvent', enabled: true }
      { category: 'AzurePolicyEvaluationDetails', enabled: true }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}

output keyVaultId string = keyVault.id
output keyVaultUri string = keyVault.properties.vaultUri
