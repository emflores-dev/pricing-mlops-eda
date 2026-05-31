// naming.bicep — Single source of truth for all resource names.
// Pattern: {type}-{workload}-{component}-{env}-{region}-{instance}
// Example: sql-pricing-source-dev-eastus2-001

@description('Environment: dev | staging | prod')
param environment string

@description('Azure region short name (e.g. eastus2)')
param location string = 'eastus2'

@description('Numeric instance suffix')
param instance string = '001'

var workload = 'pricing'

output sqlServerSourceName string = 'sql-${workload}-source-${environment}-${location}-${instance}'
output sqlServerAuditName string = 'sql-${workload}-audit-${environment}-${location}-${instance}'
output storageAccountName string = 'st${workload}${environment}${instance}'  // storage names: no hyphens, max 24 chars
output keyVaultName string = 'kv-${workload}-${environment}-${location}-${instance}'
output functionAppName string = 'func-${workload}-drift-${environment}-${location}-${instance}'
output appServicePlanName string = 'asp-${workload}-${environment}-${location}-${instance}'
output logAnalyticsName string = 'log-${workload}-${environment}-${location}-${instance}'
output appInsightsName string = 'appi-${workload}-${environment}-${location}-${instance}'
output dataFactoryName string = 'adf-${workload}-${environment}-${location}-${instance}'
