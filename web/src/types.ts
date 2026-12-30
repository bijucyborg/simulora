export type Kind =
  | "count" | "money" | "percent" | "minutes" | "length" | "weight" | "day" | "days" | "moment" | "toggle" | "text";

export interface Entry {
  label: string;
  path: string;
  kind: Kind;
  value: unknown;
  min: number | null;
  max: number | null;
  assumed?: boolean;
}
export interface Section { title: string; help: string; rows: { label: string; entries: Entry[] }[] }
export interface Pack { name: PackName; title: string; about: string; questions: string[] }
export type PackName = "load_planning" | "process_simulation" | "shift_planning";
export type RunStatus = "queued" | "running" | "succeeded" | "failed";

interface Named { id: string; name: string }
export interface ShiftData {
  name: string; start_date: string; days: number; currency: string;
  shifts: (Named & { start_minute: number; duration_minutes: number; break_minutes: number })[];
  stations: (Named & { seats: number })[];
  workers: Named[];
  kits: Named[];
  orders: { id: string; kit_id: string }[];
}
export interface LoadData {
  name: string; start_date: string; currency: string;
  cartons: Named[];
  containers: (Named & { length_mm: number; width_mm: number; height_mm: number })[];
  services: (Named & { mode: "truck" | "rail" | "vessel"; departs_minute: number; arrives_minute: number })[];
  pallet: { length_mm: number; width_mm: number; deck_height_mm: number };
}
export interface ProcessStage {
  id: string; name: string; workstations: number; mean_minutes: number;
  variability: number; absent_percent: number; rework_percent: number; rework_to_stage_id: string;
}
export interface ProcessRoute { id: string; name: string; share_percent: number; stages: string[] }
export interface ProcessData {
  name: string; start_date: string; operating_hours_per_day: number; arrivals_per_day: number;
  extra_workstations_budget: number; target_wait_minutes: number;
  target_utilization_min: number; target_utilization_max: number;
  stages: ProcessStage[]; routes: ProcessRoute[];
}
interface ScenarioBase {
  id: string; name: string; parent_id: string | null; assumptions: Section[]; caution: string;
  origin: { systems: string[]; read_at: string; notes: string[]; steps?: string[] } | null;
  people_from?: { system: string; read_at: string } | null;
  run: { id: string; status: RunStatus; error: string | null } | null;
}
export type Scenario = ScenarioBase & (
  { pack: "shift_planning"; data: ShiftData }
  | { pack: "load_planning"; data: LoadData }
  | { pack: "process_simulation"; data: ProcessData }
);

export interface Figure { label: string; value: number | string; unit: string; currency: string }
export interface Method {
  tools: { name: string; version: string; licence: string; maker: string; url: string; role: string }[];
  ai_key_here: boolean; fingerprints?: Fingerprints; repeatable?: boolean;
  solves: { goal: string; choices: number; limits: number; seconds: number; result: "best" | "close" | "good" | "none"; gap: number | null }[];
  rules: { rule: string; cases: number }[];
  simulation: { runs: number; varied: string[] } | null;
  choice?: { tried: number; runs: number; first: number; chosen: number; aim: number; calm: boolean } | null;
  tests?: { name: string; result: "passed" | "failed" | "unsure"; text: string }[];
}
export interface ShiftResult {
  method?: Method;
  plan: {
    status: string; unmet_units: number;
    orders: { order_id: string; ordered: number; completed: number }[];
    assignments: { worker_id: string; day: number; shift_id: string; station_id: string }[];
  };
  reliability: {
    order_on_time: Record<string, number>;
    stations: { station_id: string; busy_share: number }[];
  } | null;
  figures: Figure[];
}
export interface Box { carton_id: string; x: number; y: number; z: number; length_mm: number; width_mm: number; height_mm: number }
export interface Pallet { id: string; boxes: Box[]; height_mm: number; weight_g: number }
export interface Placement { pallet_id: string; x: number; y: number; z: number; length_mm: number; width_mm: number }
export interface Container { id: string; type_id: string; service_id: string; placements: Placement[] }
export interface LoadResult {
  method?: Method;
  plan: { status: string; pallets: Pallet[]; containers: Container[]; unshipped: { pallet_id: string; reason: string }[] };
  reliability: { container_on_time: Record<string, number> } | null;
  figures: Figure[];
}
export interface ProcessResult {
  method?: Method;
  plan: {
    status: string;
    bottleneck_stage_id: string;
    theoretical_capacity_per_day: number;
    rework_amplification: number;
    added_workstations: Record<string, number>;
    stages: {
      stage_id: string; base_workstations: number; added_workstations: number; total_workstations: number;
      effective_minutes_per_unit: number; expected_visits_per_day: number; analytical_utilization: number; capacity_per_day: number;
    }[];
  };
  reliability: {
    runs: number;
    throughput_per_day: number; throughput_p10: number; throughput_p90: number;
    mean_cycle_minutes: number; p50_cycle_minutes: number; p95_cycle_minutes: number;
    mean_wait_minutes: number; p50_wait_minutes: number; p95_wait_minutes: number;
    within_target_wait: number; rework_rate: number; peak_utilization: number; bottleneck_stage_id: string;
    stages: {
      stage_id: string; workstations: number; busy_share: number;
      mean_queue: number; max_queue: number; mean_wait_minutes: number; rework_count_per_day: number;
    }[];
    timeline: {
      minute: number; label: string; completed: number; reworked: number; in_queues: number;
      stages: { stage_id: string; queue: number; busy: number; capacity: number; utilization: number }[];
    }[];
    frontier: {
      extra_workstations: number; allocation: Record<string, number>;
      throughput_per_day: number; mean_wait_minutes: number; peak_utilization: number;
    }[];
  } | null;
  figures: Figure[];
}
export interface Step { did: string; by: string; seconds: number; run_id: string | null; corrected: boolean }
/** What the assistant did for one answer, written by the service and not by the AI model. */
export interface How { steps: Step[]; numbers_checked: number; model: string; model_calls: number; tokens: number; recorded?: boolean }
export type RawCall =
  | { kind: "instructions"; at: string; text: string; tools: string[] }
  | { kind: "model"; at: string; seconds: number; tokens_in: number; tokens_out: number; asked_for: string[]; wrote: string }
  | { kind: "tool"; at: string; seconds: number; tool: string; by: string; input: unknown; output: unknown; refused: boolean; run_id: string | null };
export interface AnswerRecord { calls: RawCall[] }
export interface Fingerprints { input: string; result: string; code: string }
export interface RunRecord {
  planner: string; input: unknown; simulation_settings: unknown; fingerprints: Fingerprints | null;
  solver_calls: { goal: string; calls: number; raw: { parameters: string; log: string }[] }[];
  output: { plan: unknown; reliability: unknown };
}
export interface Message {
  role: "user" | "assistant"; text: string; by?: string; unverified_numbers?: string[]; assumed?: string[]; choices?: string[]; how?: How;
  /** What was understood from the data, in the words of the assistant, and the exact steps, written by the service. */
  found?: string[]; steps?: string[]; connect?: boolean;
}
export interface Conversation { id: string; title: string; created_at: string }
export interface Comparison {
  first: string; second: string; caution: string | null;
  figures: { figure: string; first: string; second: string; difference?: string; difference_percent?: string }[];
}
export interface ModelChoice {
  provider: string; model: string; endpoint?: string; region?: string; project?: string;
}
export interface ModelState { configured: boolean; choice?: ModelChoice; has_key?: boolean }
export interface Change { op: "set"; path: string; value: string }
export interface DataSet { path: string; fields: Record<string, string> }
export interface Kind_ { kind: string; title: string; role: "erp" | "workforce" | "transport" | "any"; needs: string[]; mapping: Record<string, DataSet> }
export interface System {
  id: string; name: string; kind: string; title: string; role: Kind_["role"];
  readable: number | null; explorable: boolean;
  settings?: { url: string; host: string; port: number | null; tls: boolean; database: string; username: string; sign_in: SignIn;
    description: string; paths: string[]; mapping: Record<string, DataSet> };
}
export interface SignIn { how: "bearer" | "header" | "basic" | "oauth" | "none"; username: string; header: string; token_url: string; scope: string }
export interface SavedData { id: string; name: string; steps: string[]; works: boolean; used_at: string }
export interface PlanWish { pack: PackName; erp_id: string; other_id: string; start: string; days: number }
