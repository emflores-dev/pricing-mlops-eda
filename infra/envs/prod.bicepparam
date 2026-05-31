using '../main.bicep'

param environment = 'prod'
param location = 'eastus2'
param costCenter = 'pricing-mlops-prod'

param aadTenantId = '<your-tenant-id>'
param aadAdminObjectId = '<your-aad-group-object-id>'
param aadAdminLogin = '<your-aad-group-display-name>'

param allowedIpRanges = []
