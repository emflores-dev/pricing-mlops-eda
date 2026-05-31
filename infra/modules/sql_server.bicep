// sql_server.bicep — Azure SQL logical server with AAD-only authentication.
// One resource type: Microsoft.Sql/servers.
// No passwords — AAD admin required at deploy time.

@description('SQL Server logical name')
param serverName string

@description('Azure region')
param location string

@description('Tags applied to all resources')
param tags object

@description('AAD object ID of the SQL administrator (user or group)')
param aadAdminObjectId string

@description('AAD login name for the SQL administrator')
param aadAdminLogin string

@description('AAD tenant ID')
param aadTenantId string

@description('Allowed IP ranges for the SQL firewall (CIDR not supported — use start/end IPs)')
param allowedIpRanges array = []  // [{startIpAddress: '1.2.3.4', endIpAddress: '1.2.3.4'}]

resource sqlServer 'Microsoft.Sql/servers@2023-05-01-preview' = {
  name: serverName
  location: location
  tags: tags
  properties: {
    // AAD-only: no local SQL admin password
    azureADOnlyAuthentication: true
    administrators: {
      administratorType: 'ActiveDirectory'
      principalType: 'Group'
      login: aadAdminLogin
      sid: aadAdminObjectId
      tenantId: aadTenantId
      azureADOnlyAuthentication: true
    }
    publicNetworkAccess: 'Enabled'          // Explicit — compensating controls via firewall
    minimalTlsVersion: '1.2'
  }
}

resource allowAzureServices 'Microsoft.Sql/servers/firewallRules@2023-05-01-preview' = {
  parent: sqlServer
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource allowedIpFirewallRules 'Microsoft.Sql/servers/firewallRules@2023-05-01-preview' = [
  for (rule, i) in allowedIpRanges: {
    parent: sqlServer
    name: 'AllowedIp-${i}'
    properties: {
      startIpAddress: rule.startIpAddress
      endIpAddress: rule.endIpAddress
    }
  }
]

output sqlServerId string = sqlServer.id
output sqlServerName string = sqlServer.name
output sqlServerFqdn string = sqlServer.properties.fullyQualifiedDomainName
