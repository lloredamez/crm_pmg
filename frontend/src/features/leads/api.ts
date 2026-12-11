import { Lead, LeadPaginationResponse, User, Message, LeadHistoryItem } from './types';
import { getApiUrl } from '@/lib/config';

const getAuthHeaders = (): Record<string, string> => {
  if (typeof window !== 'undefined') {
    const token = sessionStorage.getItem('access_token');
    if (token) {
      return { Authorization: `Bearer ${token}` };
    }
  }
  return {};
};

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let errorMsg = `Erro ${res.status}`;
    try {
      const errData = await res.json();
      errorMsg = errData.detail || errorMsg;
    } catch (_) {
      errorMsg = await res.text();
    }
    throw new Error(errorMsg || 'Erro na requisição');
  }
  return res.json();
}

export async function fetchLeads(params: {
  page?: number;
  limit?: number;
  status?: string;
  search?: string;
  attendant_id?: string;
  unit_id?: string;
  banco?: string;
  tabela?: string;
  disposition?: string;
  channel?: string;
  start_date?: string | null;
  end_date?: string | null;
}): Promise<LeadPaginationResponse> {
  const API_URL = getApiUrl();
  const query = new URLSearchParams();
  if (params.page) query.append('page', params.page.toString());
  if (params.limit) query.append('limit', params.limit.toString());
  if (params.status && params.status !== 'all') query.append('status', params.status);
  if (params.search) query.append('search', params.search);
  if (params.attendant_id) query.append('attendant_id', params.attendant_id);
  if (params.unit_id && params.unit_id !== 'all') query.append('unit_id', params.unit_id);
  if (params.banco && params.banco !== 'all') query.append('banco', params.banco);
  if (params.tabela && params.tabela !== 'all') query.append('tabela', params.tabela);
  if (params.disposition && params.disposition !== 'all') query.append('disposition', params.disposition);
  if (params.channel && params.channel !== 'all') query.append('channel', params.channel);
  if (params.start_date) query.append('start_date', params.start_date);
  if (params.end_date) query.append('end_date', params.end_date);

  const res = await fetch(`${API_URL}/api/v1/leads?${query.toString()}`, {
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<LeadPaginationResponse>(res);
}

export async function fetchLeadById(leadId: string): Promise<Lead> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/leads/${encodeURIComponent(leadId)}`, {
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<Lead>(res);
}

export async function fetchUsers(): Promise<User[]> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/users`, {
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<User[]>(res);
}

export async function updateUserStatus(userId: string, status: string): Promise<User> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/users/${userId}/status`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({ status })
  });
  return handleResponse<User>(res);
}

export async function updateLeadStatus(leadId: string, status: string): Promise<Lead> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/leads/${leadId}/status`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({ status })
  });
  return handleResponse<Lead>(res);
}

export async function updateLeadDetails(
  leadId: string,
  details: {
    name?: string;
    phone?: string;
    cpf?: string | null;
    email?: string | null;
    product_name?: string | null;
    campaign_name?: string | null;
    notes?: string | null;
    verified_cpf?: string | null;
    proposal_number?: string | null;
    prazo?: number | null;
    margem?: number | null;
    valor_liberado?: number | null;
    banco?: string | null;
    tabela?: string | null;
    custom_fields?: Record<string, any>;
  }
): Promise<Lead> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/leads/${leadId}/details`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify(details)
  });
  return handleResponse<Lead>(res);
}

export async function revealLead(leadId: string): Promise<Lead> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/leads/${leadId}/reveal`, {
    method: 'POST',
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<Lead>(res);
}

export async function claimLead(leadId: string): Promise<Lead> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/leads/${leadId}/claim`, {
    method: 'POST',
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<Lead>(res);
}

export async function reassignLead(leadId: string, attendantId: string): Promise<Lead> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/leads/${leadId}/reassign`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({ attendant_id: attendantId })
  });
  return handleResponse<Lead>(res);
}

export async function bulkReassignLeads(leadIds: string[], attendantId: string): Promise<void> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/leads/bulk-reassign`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({ lead_ids: leadIds, attendant_id: attendantId })
  });
  await handleResponse<any>(res);
}

export async function fetchMessages(leadId: string): Promise<Message[]> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/messages/lead/${leadId}`, {
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<Message[]>(res);
}

export async function sendMessage(leadId: string, content: string, direction: 'inbound' | 'outbound' = 'outbound'): Promise<Message> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/messages`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({ lead_id: leadId, content, direction })
  });
  return handleResponse<Message>(res);
}

export async function createMockLead(data: { name: string; phone: string; campaign_name?: string; channel_code?: string }): Promise<void> {
  const API_URL = getApiUrl();
  const endpoint = data.channel_code ? `${API_URL}/api/v1/webhooks/${encodeURIComponent(data.channel_code)}` : `${API_URL}/api/v1/webhooks`;
  const res = await fetch(endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({
      name: data.name,
      phone: data.phone,
      campaign_name: data.campaign_name || 'Simulação Manual Web',
      channel_code: data.channel_code
    })
  });
  await handleResponse<any>(res);
}

export async function fetchLeadHistory(leadId: string): Promise<LeadHistoryItem[]> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/leads/${leadId}/history`, {
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<LeadHistoryItem[]>(res);
}

export async function toggleUserActive(userId: string): Promise<User> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/users/${userId}/toggle-active`, {
    method: 'PATCH',
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<User>(res);
}

export async function deleteUser(userId: string): Promise<void> {
  const API_URL = getApiUrl();
  const res = await fetch(`${API_URL}/api/v1/users/${userId}`, {
    method: 'DELETE',
    headers: {
      ...getAuthHeaders(),
    },
  });
  if (!res.ok) {
    let errorMsg = `Erro ${res.status}`;
    try {
      const errData = await res.json();
      errorMsg = errData.detail || errorMsg;
    } catch (_) {
      errorMsg = await res.text();
    }
    throw new Error(errorMsg || 'Falha ao excluir usuário');
  }
}

export interface AttendantPerformanceItem {
  id: string;
  name: string;
  email: string;
  role: string;
  status: string;
  total_leads: number;
  vendas: number;
  perdas: number;
  outros: number;
  valor_total_liberado: number;
  conversion_rate: number;
  avg_ticket: number;
  avg_first_contact_minutes?: number | null;
  sla_breaches: number;
}

export interface AttendantPerformanceResponse {
  items: AttendantPerformanceItem[];
  total_attendants: number;
}

export interface AnalyticsSummary {
  total_leads: number;
  prev_total_leads?: number | null;
  active_sla_leads: number;
  converted_leads: number;
  prev_converted_leads?: number | null;
  lost_leads: number;
  prev_lost_leads?: number | null;
  expired_leads: number;
  conversion_rate: number;
  avg_ticket: number;
  total_valor_liberado: number;
  valor_liberado_ativos: number;
  valor_liberado_convertidos: number;
  valor_liberado_perdidos: number;
  avg_first_contact_minutes?: number | null;
  avg_resolution_hours?: number | null;
  sla_compliance_rate: number;
  total_sla_breaches: number;
}

export interface AnalyticsTimelinePoint {
  date: string;
  label: string;
  total: number;
  converted: number;
  lost: number;
  valor_liberado: number;
}

export interface AnalyticsFunnelStage {
  stage: string;
  label: string;
  count: number;
  percentage: number;
}

export interface AnalyticsLossReason {
  name: string;
  category?: string | null;
  count: number;
  percentage: number;
}

export interface AnalyticsChannelItem {
  channel: string;
  total: number;
  converted: number;
  lost: number;
  conversion_rate: number;
  valor_liberado: number;
}

export interface AnalyticsBankItem {
  banco: string;
  total: number;
  converted: number;
  valor_liberado: number;
  avg_ticket: number;
}

export interface AnalyticsUnitItem {
  unit_id?: string | null;
  unit_name: string;
  total: number;
  converted: number;
  conversion_rate: number;
  valor_liberado: number;
  sla_breaches: number;
}

export interface AnalyticsSlaBreakdown {
  first_contact_timeout: number;
  disposition_timeout: number;
  reallocated: number;
  marked_expired: number;
}

export interface DashboardAnalyticsResponse {
  summary: AnalyticsSummary;
  timeline: AnalyticsTimelinePoint[];
  funnel: AnalyticsFunnelStage[];
  loss_reasons: AnalyticsLossReason[];
  by_channel: AnalyticsChannelItem[];
  by_bank: AnalyticsBankItem[];
  by_unit: AnalyticsUnitItem[];
  sla_breakdown: AnalyticsSlaBreakdown;
}

export async function fetchAttendantPerformance(params?: {
  year?: number | 'all';
  month?: number | 'all';
  startDate?: string | null;
  endDate?: string | null;
  unitId?: string;
  channel?: string;
}): Promise<AttendantPerformanceResponse> {
  const API_URL = getApiUrl();
  const query = new URLSearchParams();
  if (params?.startDate) {
    query.append('start_date', params.startDate);
  }
  if (params?.endDate) {
    query.append('end_date', params.endDate);
  }
  if (!params?.startDate && !params?.endDate) {
    if (params?.year && params.year !== 'all') {
      query.append('year', params.year.toString());
    }
    if (params?.month !== undefined && params.month !== 'all') {
      query.append('month', (Number(params.month) + 1).toString());
    }
  }
  if (params?.unitId && params.unitId !== 'all') {
    query.append('unit_id', params.unitId);
  }
  if (params?.channel && params.channel !== 'all') {
    query.append('channel', params.channel);
  }

  const res = await fetch(`${API_URL}/api/v1/leads/performance?${query.toString()}`, {
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<AttendantPerformanceResponse>(res);
}

export async function fetchDashboardAnalytics(params?: {
  startDate?: string | null;
  endDate?: string | null;
  unitId?: string;
  channel?: string;
}): Promise<DashboardAnalyticsResponse> {
  const API_URL = getApiUrl();
  const query = new URLSearchParams();
  if (params?.startDate) query.append('start_date', params.startDate);
  if (params?.endDate) query.append('end_date', params.endDate);
  if (params?.unitId && params.unitId !== 'all') query.append('unit_id', params.unitId);
  if (params?.channel && params.channel !== 'all') query.append('channel', params.channel);

  const res = await fetch(`${API_URL}/api/v1/leads/analytics?${query.toString()}`, {
    headers: {
      ...getAuthHeaders(),
    },
  });
  return handleResponse<DashboardAnalyticsResponse>(res);
}

