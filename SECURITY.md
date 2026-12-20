# Security policy

Do not report vulnerabilities through public issues. Share a minimal reproduction privately with
the repository owner and avoid accessing data that is not yours.

Never commit `.env` files, API keys, database credentials, production payloads, or exported logs.
The credentials in `.env.example` are placeholders and must be replaced for every deployment.

This is a portfolio reference implementation, not a certified payment processor. Deployments that
handle real funds require independent security, compliance, privacy, and operational review.
