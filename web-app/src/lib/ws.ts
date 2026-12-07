import { ConnectionStatus, TridentEvent } from "./types";

export function getWsBaseUrl(): string {
  const raw = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000";
  return raw.replace(/\/+$/, "");
}

export interface TaskEventSocketOptions {
  taskId: string;
  initialAfterSeq: number;
  onEvent: (event: TridentEvent) => void;
  onStatusChange: (status: ConnectionStatus) => void;
}

export class TaskEventSocket {
  private readonly taskId: string;
  private afterSeq: number;
  private readonly onEvent: (event: TridentEvent) => void;
  private readonly onStatusChange: (status: ConnectionStatus) => void;

  private ws: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private attempt = 0;
  private closedManually = false;

  constructor(options: TaskEventSocketOptions) {
    this.taskId = options.taskId;
    this.afterSeq = options.initialAfterSeq;
    this.onEvent = options.onEvent;
    this.onStatusChange = options.onStatusChange;
  }

  connect(): void {
    if (this.closedManually) {
      return;
    }
    this.clearReconnectTimer();

    const url = `${getWsBaseUrl()}/tasks/${encodeURIComponent(
      this.taskId
    )}/events?after_seq=${this.afterSeq}`;

    let socket: WebSocket;
    try {
      socket = new WebSocket(url);
    } catch {
      this.scheduleReconnect();
      return;
    }

    this.ws = socket;

    socket.onopen = () => {
      if (this.closedManually) {
        socket.close();
        return;
      }
      this.attempt = 0;
      this.onStatusChange("live");
    };

    socket.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(String(msg.data)) as TridentEvent;
        if (typeof parsed.seq === "number" && parsed.seq > this.afterSeq) {
          this.afterSeq = parsed.seq;
        }
        this.onEvent(parsed);
      } catch {
        // Ignore malformed frame
      }
    };

    socket.onerror = () => {
      // onclose will handle reconnect
    };

    socket.onclose = (ev) => {
      this.ws = null;
      if (this.closedManually) {
        this.onStatusChange("offline");
        return;
      }
      if (ev.code === 4404) {
        this.onStatusChange("offline");
        return;
      }
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect(): void {
    if (this.closedManually) {
      return;
    }
    this.onStatusChange("reconnecting");
    const delayMs = Math.min(15000, 1000 * Math.pow(2, this.attempt));
    this.attempt += 1;
    this.reconnectTimer = setTimeout(() => {
      this.connect();
    }, delayMs);
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  forceReconnect(): void {
    this.clearReconnectTimer();
    this.attempt = 0;
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // Ignore
      }
      this.ws = null;
    }
    this.connect();
  }

  close(): void {
    this.closedManually = true;
    this.clearReconnectTimer();
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // Ignore
      }
      this.ws = null;
    }
    this.onStatusChange("offline");
  }
}
