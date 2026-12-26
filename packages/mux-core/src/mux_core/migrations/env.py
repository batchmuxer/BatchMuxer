from alembic import context

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("BatchMuxer migrations require an application-managed connection")
context.configure(connection=connection)
with context.begin_transaction():
    context.run_migrations()
