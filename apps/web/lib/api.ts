import createClient from "openapi-fetch";

import type { components, paths } from "./api.d";
import type { Preferences } from "./prefs";
import { EXPIRED_MESSAGE, getToken } from "./auth";

export type TaskRead = components["schemas"]["TaskRead"];
export type TaskEventRead = components["schemas"]["TaskEventRead"];
export type TaskList = components["schemas"]["TaskList"];
export type SavedList = components["schemas"]["SavedList"];
export type UsageRead = components["schemas"]["UsageRead"];
export type ExportRead = components["schemas"]["ExportRead"];
export type DeletionRead = components["schemas"]["DeletionRead"];
export type ContextArtifactRead = components["schemas"]["ContextArtifactRead"];

export const API_URL = process.env.NEXT_PUBLIC_RELAY_API_URL ?? "http://localhost:8000";

const client = createClient<paths>({ baseUrl: API_URL, fetch: (req) => globalThis.fetch(req) });
client.use({
  onRequest({ request }) {
    const token = getToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
});

export function message(error: unknown, status: number): string {
  const e = error as { message?: string } | undefined;
  if (status === 401) return EXPIRED_MESSAGE;
  return e?.message ?? `Request failed (${status})`;
}

let unanswered: { request: string; key: string } | null = null;

export async function createTask(
  objective: string,
  contextUrl?: string,
  artifactIds: string[] = [],
): Promise<TaskRead> {
  // Sent again after a lost response, the same request keeps its key, so it never makes a second
  // task. Once a task was made, or the request changed, it is a new one.
  const request = JSON.stringify([objective, contextUrl, artifactIds]);
  if (unanswered?.request !== request) unanswered = { request, key: crypto.randomUUID() };
  const { data, error, response } = await client.POST("/v1/tasks", {
    headers: { "Idempotency-Key": unanswered.key },
    body: { objective, context_url: contextUrl || null, context_artifact_ids: artifactIds },
  });
  if (!data) throw new Error(message(error, response.status));
  unanswered = null;
  return data;
}

export async function getTask(id: string): Promise<TaskRead> {
  const { data, error, response } = await client.GET("/v1/tasks/{task_id}", {
    params: { path: { task_id: id } },
  });
  if (!data) throw new Error(message(error, response.status));
  return data;
}

export async function listEvents(id: string, after: number): Promise<TaskEventRead[]> {
  const { data, error, response } = await client.GET("/v1/tasks/{task_id}/events", {
    params: { path: { task_id: id }, query: { after } },
  });
  // The route also declares text/event-stream, so openapi-fetch cannot type the JSON body.
  const page = data as components["schemas"]["TaskEventList"] | undefined;
  if (!page) throw new Error(message(error, response.status));
  return page.items;
}

export type CancellationRead = components["schemas"]["CancellationRead"];

export async function cancelTask(id: string): Promise<CancellationRead> {
  const { data, error, response } = await client.POST("/v1/tasks/{task_id}/cancellations", {
    params: { path: { task_id: id } },
  });
  if (error) throw new Error(message(error, response.status));
  return data;
}

export async function answerTask(id: string, answer: string): Promise<void> {
  const { error, response } = await client.POST("/v1/tasks/{task_id}/inputs", {
    params: { path: { task_id: id } },
    body: { answer },
  });
  if (error) throw new Error(message(error, response.status));
}

export async function listTasks(opts: { state?: TaskRead["state"]; cursor?: string } = {}): Promise<TaskList> {
  const { data, error, response } = await client.GET("/v1/tasks", { params: { query: opts } });
  if (!data) throw new Error(message(error, response.status));
  return data;
}

export async function deleteTask(id: string): Promise<void> {
  const { error, response } = await client.DELETE("/v1/tasks/{task_id}", {
    params: { path: { task_id: id } },
  });
  if (error) throw new Error(message(error, response.status));
}

export async function listSaved(cursor?: string): Promise<SavedList> {
  const { data, error, response } = await client.GET("/v1/saved", {
    params: { query: cursor ? { cursor } : {} },
  });
  if (!data) throw new Error(message(error, response.status));
  return data;
}

export async function saveTask(id: string): Promise<void> {
  const { error, response } = await client.PUT("/v1/saved/{task_id}", {
    params: { path: { task_id: id } },
  });
  if (error) throw new Error(message(error, response.status));
}

export async function unsaveTask(id: string): Promise<void> {
  const { error, response } = await client.DELETE("/v1/saved/{task_id}", {
    params: { path: { task_id: id } },
  });
  if (error) throw new Error(message(error, response.status));
}

export async function getPreferences(): Promise<Preferences> {
  const { data, error, response } = await client.GET("/v1/preferences");
  if (!data) throw new Error(message(error, response.status));
  return data;
}

export async function patchPreferences(patch: Partial<Preferences>): Promise<Preferences> {
  const { data, error, response } = await client.PATCH("/v1/preferences", { body: patch });
  if (!data) throw new Error(message(error, response.status));
  return data;
}

export async function getUsage(): Promise<UsageRead> {
  const { data, error, response } = await client.GET("/v1/usage");
  if (!data) throw new Error(message(error, response.status));
  return data;
}

export async function exportData(): Promise<ExportRead> {
  const { data, error, response } = await client.POST("/v1/privacy/exports");
  if (!data) throw new Error(message(error, response.status));
  return data;
}

export async function requestDeletion(): Promise<DeletionRead> {
  const { data, error, response } = await client.POST("/v1/privacy/deletion-requests");
  if (!data) throw new Error(message(error, response.status));
  return data;
}

/** Raw-body upload: openapi-fetch has no typed path for a binary request body. */
export async function uploadContext(file: File): Promise<ContextArtifactRead> {
  const token = getToken();
  const res = await fetch(`${API_URL}/v1/contexts`, {
    method: "POST",
    headers: { "Content-Type": file.type, ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: file,
  });
  if (!res.ok) throw new Error(message(await res.json().catch(() => undefined), res.status));
  return (await res.json()) as ContextArtifactRead;
}

export async function deleteContext(id: string): Promise<void> {
  const { error, response } = await client.DELETE("/v1/contexts/{artifact_id}", {
    params: { path: { artifact_id: id } },
  });
  if (error) throw new Error(message(error, response.status));
}
