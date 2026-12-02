# Alembic migrations

Arborescence Alembic pour le backend RecoverAI.

Commandes courantes (dans le conteneur backend) :

- `alembic current`
- `alembic revision --autogenerate -m "<message>"`
- `alembic upgrade head`
- `alembic downgrade -1`

## Démarrage automatique

Au lancement du conteneur backend, `python -m app.database.bootstrap` applique
`alembic upgrade head`, les seeds (rôles, environnements) puis crée l'administrateur
initial si `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` sont définis. Toutes ces
étapes sont idempotentes.
