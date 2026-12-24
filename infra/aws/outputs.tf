output "address" {
  description = "Open this in a browser."
  value       = module.site.address
}

output "bucket" {
  value = module.site.bucket
}

output "distribution_id" {
  value = module.site.distribution_id
}

output "parameters" {
  description = "Folder in the Parameter Store for database_url and jwt_secret"
  value       = local.parameters
}

output "functions" {
  description = "For a rollback: names and the versions that are live now"
  value       = { for name, f in { api = module.api, engine = module.engine, tasks = module.tasks } : name => { name = f.name, version = f.version } }
}
