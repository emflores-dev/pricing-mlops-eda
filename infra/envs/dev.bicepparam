using '../main.bicep'

param environment = 'dev'
param location = 'eastus2'
param costCenter = 'pricing-mlops-dev'

// Replace with your actual AAD values before deploying
param aadTenantId = '<your-tenant-id>'
param aadAdminObjectId = '<your-aad-group-object-id>'
param aadAdminLogin = '<your-aad-group-display-name>'

// Add your dev machine or CI runner IP here
param allowedIpRanges = []
