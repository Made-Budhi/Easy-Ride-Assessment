/** API contract types mirroring backend/api/schemas.py and MCP tool payloads. */

export type ToolTraceItem = {
  server: string; // 'fleet' (MCP A) | 'booking' (MCP B)
  tool: string;
  duration_ms: number;
  ok: boolean;
  error?: string | null;
};

export type CarInfo = {
  id: string;
  make: string;
  model: string;
  year: number;
  transmission: 'auto' | 'manual';
  seats: number;
  daily_rate_idr: number;
  home_location_code: string;
  home_location_name?: string;
  description?: string;
  image_emoji?: string;
  estimated_total_idr?: number;
};

export type QuoteLine = { label: string; amount_idr: number };
export type Quote = { currency: string; lines: QuoteLine[]; total_idr: number };

export type BookingExtra = {
  extra_id: string;
  name?: string;
  price_idr_snapshot: number;
  price_type_snapshot: 'per_day' | 'flat';
};

export type BookingInfo = {
  booking_code: string;
  status: 'confirmed' | 'cancelled' | string;
  car?: {
    id?: string;
    make?: string;
    model?: string;
    year?: number;
    transmission?: string;
    seats?: number;
    image_emoji?: string;
  };
  car_label?: string; // session-list payloads use a flat label instead
  image_emoji?: string;
  pickup_date: string; // YYYY-MM-DD
  return_date: string; // YYYY-MM-DD
  days?: number;
  pickup_location?: { code: string; name: string; delivery_fee_idr: number };
  extras?: BookingExtra[];
  quote?: Quote;
  total_idr?: number;
  created_at?: string;
  cancelled_at?: string | null;
  note?: string;
};

export type Card =
  | { type: 'car_results'; days?: number; cars: CarInfo[] }
  | { type: 'booking_confirmation'; booking: BookingInfo }
  | { type: 'booking_status'; booking: BookingInfo };

export type ChatRole = 'user' | 'assistant';

export type ChatMessage = {
  id: string;
  role: ChatRole;
  content: string;
  tool_trace: ToolTraceItem[];
  cards: Card[];
  created_at?: string;
};

export type ChatResponse = {
  session_id: string;
  reply: string;
  tool_trace: ToolTraceItem[];
  cards: Card[];
};

export type Health = {
  status: 'ok' | 'degraded' | string;
  db: boolean;
  mcp_fleet: boolean;
  mcp_booking: boolean;
  llm_configured: boolean;
  model: string;
};
