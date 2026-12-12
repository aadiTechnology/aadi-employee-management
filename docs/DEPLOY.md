# Deploying Employee Management

1. DNS: an A record for `employees.aaditechnology.com` pointing at the Coolify server (the owner adds it).
2. Database: on the platform PostgreSQL create the database `employees` and two roles (a migrator that creates tables, a runtime role that cannot). Do not use the shared database inside Identity's stack.
3. Identity (platform admin console): register the product `employees` (initiate URL `https://employees.aaditechnology.com/auth/login`); the OAuth client `employees-web`
   (redirect `https://employees.aaditechnology.com/auth/callback`, logout return `https://employees.aaditechnology.com/`); a plan with the features the company may use;
   a service client for audience `Aadi Identity` with scopes `identity:enrol`, `identity:remove`, `identity:entitlements`.
4. Coolify: a new application from this repository, build pack Docker Compose, file `docker-compose.coolify.yml`, domain on `employees-web`, port 80. Set the variables from `.env.example`.
5. Check `/health`, sign in from the Identity hub with a person who has the product, and add an employee.
