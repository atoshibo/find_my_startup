# Shared Schemas

This directory contains shared schemas and models that can be used across backend and worker services.

In a production setup, you might want to:
- Create a shared Python package
- Use Pydantic models here that both services import
- Share validation logic and type definitions

For now, models are duplicated in both services for simplicity.


