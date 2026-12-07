import {
  ApprovalRequest,
  ApprovalResponse,
  ControlRequest,
  ControlResponse,
  RedactedReport,
  Task,
  TaskDetailResponse,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  const raw = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
  return raw.replace(/\/+$/, "");
}

export function getScreenshotUrl(screenshotId: string): string {
  return `${getApiBaseUrl()}/files/screenshots/${encodeURIComponent(screenshotId)}`;
}

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown; message?: unknown };
    if (typeof data.detail === "string" && data.detail.trim()) {
      return data.detail;
    }
    if (typeof data.message === "string" && data.message.trim()) {
      return data.message;
    }
  } catch {
    // Ignore non-JSON error body
  }
  return response.statusText || `Request failed with status ${response.status}`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, init);
  } catch {
    throw new ApiError(
      0,
      "Unable to reach the TRIDENT API server. Verify the backend is running."
    );
  }

  if (!response.ok) {
    const msg = await parseErrorMessage(response);
    throw new ApiError(response.status, msg);
  }

  return (await response.json()) as T;
}

export async function createTask(
  grievance: string,
  invoiceFile?: File | null
): Promise<Task> {
  const formData = new FormData();
  formData.append("grievance", grievance);
  if (invoiceFile) {
    formData.append("invoice", invoiceFile);
  }
  return requestJson<Task>("/tasks", {
    method: "POST",
    body: formData,
  });
}

export async function listTasks(): Promise<Task[]> {
  return requestJson<Task[]>("/tasks", { cache: "no-store" });
}

export async function getTaskDetail(taskId: string): Promise<TaskDetailResponse> {
  return requestJson<TaskDetailResponse>(
    `/tasks/${encodeURIComponent(taskId)}`,
    { cache: "no-store" }
  );
}

export async function submitApproval(
  taskId: string,
  body: ApprovalRequest
): Promise<ApprovalResponse> {
  return requestJson<ApprovalResponse>(
    `/tasks/${encodeURIComponent(taskId)}/approval`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }
  );
}

export async function sendControl(
  taskId: string,
  body: ControlRequest
): Promise<ControlResponse> {
  return requestJson<ControlResponse>(
    `/tasks/${encodeURIComponent(taskId)}/control`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }
  );
}

export async function getTaskReport(taskId: string): Promise<RedactedReport> {
  return requestJson<RedactedReport>(
    `/tasks/${encodeURIComponent(taskId)}/report`,
    { cache: "no-store" }
  );
}

export async function getTaskReportPdf(taskId: string): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(
      `${getApiBaseUrl()}/tasks/${encodeURIComponent(taskId)}/report.pdf`,
      { cache: "no-store" }
    );
  } catch {
    throw new ApiError(
      0,
      "Unable to reach the TRIDENT API server. Verify the backend is running."
    );
  }

  if (!response.ok) {
    const msg = await parseErrorMessage(response);
    throw new ApiError(response.status, msg);
  }

  return response.blob();
}
