// Types shared by the web and mobile apps.
// From week 6 on, API types are generated from FastAPI's /openapi.json with
// openapi-typescript into src/api.ts. Until then this holds hand-written types.

export type HealthResponse = {
  status: 'ok';
  version: string;
};
