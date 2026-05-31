using '../main.bicep'

param environment = 'staging'
param location = 'eastus2'
param costCenter = 'pricing-mlops-staging'

param aadTenantId = '<your-tenant-id>'
param aadAdminObjectId = '<your-aad-group-object-id>'
param aadAdminLogin = '<your-aad-group-display-name>'

param allowedIpRanges = []
