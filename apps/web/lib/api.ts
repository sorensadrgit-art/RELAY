import createClient from "openapi-fetch";

import type { components, paths } from "./api.d";
import { getToken } from "./auth";

export type TaskRead = components["schemas"]["TaskRead"];
export type TaskEventRead = components["schemas"]["TaskEventRead"];
export type TaskList = components["schemas"]["TaskList"];
export type SavedList = components["schemas"]["SavedList"];

export const API_URL = process.env.NEXT_PUBLIC_RELAY_API_URL ?? "http://localhost:8000";

const client = createClient<paths>({ baseUrl: API_URL });
client.use({
  onRequest({ request }) {
    const token = getToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
});

export function message(error: unknown, status: number): string {
  const e = error as { message?: string } | undefined;
  if (status === 401) return "Sign-in token missing or expired.";
  return e?.message ?? `Request failed (${status})`;
}

export async function createTask(objective: string, contextUrl?: string): Promise<TaskRead> {
  const { data, error, response } = await client.POST("/v1/tasks", {
    // One key per submit: a retry of the same submit never makes a second task.
    headers: { "Idempotency-Key": crypto.randomUUID() },
    body: { objective, context_url: contextUrl || null },
  });
  if (!data) throw new Error(message(error, response.status));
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

export async function cancelTask(id: string): Promise<void> {
  const { error, response } = await client.POST("/v1/tasks/{task_id}/cancellations", {
    params: { path: { task_id: id } },
  });
  if (error) throw new Error(message(error, response.status));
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
