export interface Memory {
  id: string;
  kind: 'preference' | 'decision' | 'fact' | 'contact' | 'workflow';
  value: string;
  scope: string;
  confidence: number;
  created_at: string;
}

export interface Task {
  id: string;
  title: string;
  goal: string;
  scope: string;
  state: 'pending_approval' | 'approved' | 'running' | 'completed' | 'failed' | 'cancelled';
  action_type?: string;
  action_payload?: Record<string, any>;
  result?: string;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
  attachments?: { id: string; filename: string; url: string }[];
}

export interface Conversation {
  id: string;
  project_id?: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count?: number;
  last_message?: string;
  messages?: Message[];
  handoff_sessions?: HandoffSession[];
}

export interface HealthInfo {
  status: string;
  provider: string;
  provider_id: string;
  metrics: {
    memories_count: number;
    conversations_count: number;
    tasks_count: number;
  };
}

export interface HandoffStep {
  id: string;
  session_id: string;
  step_number: number;
  action_type: 'navigate' | 'click' | 'type' | 'scroll' | 'extract' | 'checkpoint' | 'finish';
  description: string;
  target?: string;
  cursor_x?: number;
  cursor_y?: number;
  screenshot_url?: string;
  status: 'running' | 'success' | 'failed';
  created_at: string;
}

export interface HandoffResultItem {
  title: string;
  image_url?: string;
  price?: string;
  source?: string;
  location?: string;
  url?: string;
}

export interface HandoffSession {
  id: string;
  conversation_id?: string;
  title: string;
  goal: string;
  target_url: string;
  preset?: 'shopping' | 'research' | 'travel' | 'reservation' | 'custom';
  state: 'queued' | 'running' | 'paused' | 'waiting_approval' | 'completed' | 'failed' | 'cancelled';
  current_step: number;
  total_steps: number;
  current_action?: string;
  current_screenshot_url?: string;
  cursor_x?: number;
  cursor_y?: number;
  result_summary?: string;
  result_data?: HandoffResultItem[];
  created_at: string;
  updated_at: string;
  steps?: HandoffStep[];
}
