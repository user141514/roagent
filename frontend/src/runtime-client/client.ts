import createClient from "openapi-fetch";

import type { paths } from "./schema";

export function createRuntimeClient(baseUrl = "http://127.0.0.1:8000") {
  return createClient<paths>({ baseUrl });
}

export type RuntimeClient = ReturnType<typeof createRuntimeClient>;
