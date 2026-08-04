"use client";

import { useState, useEffect, useCallback } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { API_BASE_URL } from "@/lib/api";
import {
  Users, FileText, MapPin, TrendingUp, ShieldCheck,
  Settings, RefreshCw, ChevronLeft, ChevronRight,
  Loader2, CheckCircle2, XCircle, Building2, Trash2,
  ToggleLeft, ToggleRight, AlertTriangle, Crown, LifeBuoy, Search
} from "lucide-react";

// ─── Helpers ─────────────────────────────────────────────────────────────────

async function adminFetch(path: string, options: RequestInit = {}) {
  const res = await fetch(`${API_BASE_URL}/admin${path}`, {
    ...options,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Lỗi API");
  }
  return res.json();
}

// ─── Types ────────────────────────────────────────────────────────────────────

interface Stats {
  total_users: number;
  total_proposals: number;
  done_proposals: number;
  failed_proposals: number;
  success_rate: number;
  total_venues: number;
  total_organizations: number;
  open_tickets: number;
}

interface TicketRow {
  id: string;
  summary: string;
  description: string;
  page_context: string | null;
  status: "open" | "in_progress" | "resolved";
  reporter_name: string | null;
  reporter_email: string | null;
  created_at: string;
}

interface AISetting {
  gemini_model: string;
  groq_model: string;
  llm_temperature: number;
  max_venues_per_proposal: number;
  use_mock_llm: boolean;
  system_prompt: string;
}

interface UserRow {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
  org_name: string;
  export_count: number;
  created_at: string;
  platform_role: "member" | "moderator" | "smod" | "admin";
  is_banned: boolean;
}

interface VenueRow {
  id: string;
  name: string;
  city: string;
  district: string | null;
  avg_rating: number | null;
  is_partner: boolean;
  data_quality_score: number;
  created_at: string;
}

// ─── Stat Card ───────────────────────────────────────────────────────────────

function StatCard({
  label, value, icon: Icon, color, sub,
}: {
  label: string; value: string | number; icon: any; color: string; sub?: string;
}) {
  return (
    <div className="bg-white rounded-2xl p-5 shadow-sm border border-slate-100 flex items-start gap-4 hover:shadow-md transition-shadow">
      <div className={`p-3 rounded-xl ${color}`}>
        <Icon className="h-6 w-6 text-white" />
      </div>
      <div>
        <p className="text-sm text-slate-500 font-medium">{label}</p>
        <p className="text-2xl font-bold text-slate-800 mt-0.5">{value}</p>
        {sub && <p className="text-xs text-slate-400 mt-0.5">{sub}</p>}
      </div>
    </div>
  );
}

// ─── Section Header ───────────────────────────────────────────────────────────

function SectionHeader({ title, icon: Icon }: { title: string; icon: any }) {
  return (
    <div className="flex items-center gap-2 mb-4">
      <Icon className="h-5 w-5 text-emerald-600" />
      <h2 className="text-lg font-semibold text-slate-800">{title}</h2>
    </div>
  );
}

// ─── Platform Role Badge ────────────────────────────────────────────────────────

function PlatformRoleBadge({ role }: { role: string }) {
  const map: Record<string, string> = {
    admin: "bg-red-100 text-red-700",
    smod: "bg-orange-100 text-orange-700",
    moderator: "bg-amber-100 text-amber-700",
    member: "bg-slate-100 text-slate-500",
  };
  return (
    <span className={`text-xs font-semibold px-2 py-0.5 rounded-full ${map[role] ?? "bg-gray-100 text-gray-600"}`}>
      {role}
    </span>
  );
}

// ─── Main Page ────────────────────────────────────────────────────────────────

export default function AdminPage() {
  const { user, isLoading: authLoading } = useAuth();
  const router = useRouter();

  const [activeTab, setActiveTab] = useState<"stats" | "ai" | "users" | "venues" | "tickets">("stats");
  const [stats, setStats] = useState<Stats | null>(null);
  const [aiSettings, setAiSettings] = useState<AISetting | null>(null);
  const [aiDraft, setAiDraft] = useState<Partial<AISetting>>({});
  const [aiSaving, setAiSaving] = useState(false);
  const [aiMsg, setAiMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const [users, setUsers] = useState<UserRow[]>([]);
  const [usersTotal, setUsersTotal] = useState(0);
  const [usersPage, setUsersPage] = useState(1);
  const [usersLoading, setUsersLoading] = useState(false);

  const [venues, setVenues] = useState<VenueRow[]>([]);
  const [venuesTotal, setVenuesTotal] = useState(0);
  const [venuesPage, setVenuesPage] = useState(1);
  const [venuesLoading, setVenuesLoading] = useState(false);
  const [venuesSearch, setVenuesSearch] = useState("");

  const [tickets, setTickets] = useState<TicketRow[]>([]);
  const [ticketsTotal, setTicketsTotal] = useState(0);
  const [ticketsPage, setTicketsPage] = useState(1);
  const [ticketsLoading, setTicketsLoading] = useState(false);
  const [ticketsStatusFilter, setTicketsStatusFilter] = useState<string>("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Auth guard
  useEffect(() => {
    if (!authLoading && (!user || !user.is_platform_admin)) {
      router.replace("/dashboard");
    }
  }, [user, authLoading, router]);

  // Load stats + AI settings on mount
  const loadStatsAndSettings = useCallback(async () => {
    try {
      setLoading(true);
      const [s, a] = await Promise.all([
        adminFetch("/stats"),
        adminFetch("/settings"),
      ]);
      setStats(s);
      setAiSettings(a);
      setAiDraft(a);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadStatsAndSettings(); }, [loadStatsAndSettings]);

  // Load users
  const loadUsers = useCallback(async (page = 1) => {
    setUsersLoading(true);
    try {
      const data = await adminFetch(`/users?page=${page}&page_size=15`);
      setUsers(data.items);
      setUsersTotal(data.total);
      setUsersPage(page);
    } catch { } finally {
      setUsersLoading(false);
    }
  }, []);

  // Load venues
  const loadVenues = useCallback(async (page = 1, search = "") => {
    setVenuesLoading(true);
    try {
      const qs = search ? `&search=${encodeURIComponent(search)}` : "";
      const data = await adminFetch(`/venues?page=${page}&page_size=15${qs}`);
      setVenues(data.items);
      setVenuesTotal(data.total);
      setVenuesPage(page);
    } catch { } finally {
      setVenuesLoading(false);
    }
  }, []);

  // Load tickets
  const loadTickets = useCallback(async (page = 1, statusFilter = "") => {
    setTicketsLoading(true);
    try {
      const qs = statusFilter ? `&status_filter=${statusFilter}` : "";
      const data = await adminFetch(`/tickets?page=${page}&page_size=15${qs}`);
      setTickets(data.items);
      setTicketsTotal(data.total);
      setTicketsPage(page);
    } catch { } finally {
      setTicketsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === "users") loadUsers(1);
    if (activeTab === "tickets") loadTickets(1, ticketsStatusFilter);
  }, [activeTab, loadUsers, loadTickets]);

  // Debounced venue search — fires immediately when the tab opens or the
  // search box is cleared, waits for typing to settle otherwise so every
  // keystroke doesn't hit the API.
  useEffect(() => {
    if (activeTab !== "venues") return;
    const timer = setTimeout(() => loadVenues(1, venuesSearch), venuesSearch ? 400 : 0);
    return () => clearTimeout(timer);
  }, [activeTab, venuesSearch, loadVenues]);

  // Change ticket status
  const changeTicketStatus = async (ticketId: string, newStatus: string) => {
    try {
      await adminFetch(`/tickets/${ticketId}/status`, {
        method: "PUT",
        body: JSON.stringify({ status: newStatus }),
      });
      // If a status filter is active and this update moves the ticket out
      // of it (e.g. resolving one while filtered to "Mới"), drop it from
      // the visible list instead of leaving it looking stale until the tab
      // is reloaded.
      const movedOutOfFilter = ticketsStatusFilter && newStatus !== ticketsStatusFilter;
      setTickets(prev =>
        movedOutOfFilter
          ? prev.filter(t => t.id !== ticketId)
          : prev.map(t => t.id === ticketId ? { ...t, status: newStatus as TicketRow["status"] } : t)
      );
      if (movedOutOfFilter) setTicketsTotal(prev => Math.max(0, prev - 1));
    } catch (e: any) {
      alert(e.message);
    }
  };

  // Save AI settings
  const saveAiSettings = async () => {
    setAiSaving(true);
    setAiMsg(null);
    try {
      const updated = await adminFetch("/settings", {
        method: "PUT",
        body: JSON.stringify(aiDraft),
      });
      setAiSettings(updated);
      setAiDraft(updated);
      setAiMsg({ type: "ok", text: "Cài đặt đã được lưu và áp dụng ngay!" });
    } catch (e: any) {
      setAiMsg({ type: "err", text: e.message });
    } finally {
      setAiSaving(false);
    }
  };

  // Change user role
  const changeRole = async (userId: string, newRole: string) => {
    try {
      await adminFetch(`/users/${userId}/role`, {
        method: "PUT",
        body: JSON.stringify({ role: newRole }),
      });
      setUsers(prev => prev.map(u => u.id === userId ? { ...u, role: newRole } : u));
    } catch (e: any) {
      alert(e.message);
    }
  };

  // Change platform_role (staff tier) — Admin tier only
  const changePlatformRole = async (userId: string, newRole: string) => {
    try {
      await adminFetch(`/users/${userId}/platform-role`, {
        method: "PUT",
        body: JSON.stringify({ platform_role: newRole }),
      });
      setUsers(prev => prev.map(u => u.id === userId ? { ...u, platform_role: newRole as UserRow["platform_role"] } : u));
    } catch (e: any) {
      alert(e.message);
    }
  };

  // Ban / unban a user account — Admin tier only
  const toggleBan = async (u: UserRow) => {
    const action = u.is_banned ? "unban" : "ban";
    if (!u.is_banned && !confirm(`Chặn tài khoản ${u.email}?`)) return;
    try {
      await adminFetch(`/users/${u.id}/${action}`, { method: "POST" });
      setUsers(prev => prev.map(x => x.id === u.id ? { ...x, is_banned: !u.is_banned } : x));
    } catch (e: any) {
      alert(e.message);
    }
  };

  // Delete a user account — Admin tier only
  const deleteUser = async (u: UserRow) => {
    if (!confirm(`Xóa vĩnh viễn tài khoản ${u.email}? Hành động này không thể hoàn tác.`)) return;
    try {
      await adminFetch(`/users/${u.id}`, { method: "DELETE" });
      setUsers(prev => prev.filter(x => x.id !== u.id));
      setUsersTotal(t => t - 1);
    } catch (e: any) {
      alert(e.message);
    }
  };

  // Delete venue
  const deleteVenue = async (venueId: string) => {
    if (!confirm("Bạn chắc chắn muốn xóa venue này?")) return;
    try {
      await adminFetch(`/venues/${venueId}`, { method: "DELETE" });
      setVenues(prev => prev.filter(v => v.id !== venueId));
      setVenuesTotal(t => t - 1);
    } catch (e: any) {
      alert(e.message);
    }
  };

  if (authLoading || (!user)) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <Loader2 className="h-8 w-8 animate-spin text-emerald-500" />
      </div>
    );
  }

  if (!user.is_platform_admin) return null;

  const tabs = [
    { id: "stats", label: "Thống kê", icon: TrendingUp },
    { id: "ai", label: "Cài đặt AI", icon: Settings },
    { id: "users", label: "Users", icon: Users },
    { id: "venues", label: "Venues", icon: MapPin },
    { id: "tickets", label: "Hỗ trợ", icon: LifeBuoy },
  ] as const;

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Header */}
      <div className="bg-white border-b sticky top-0 z-10 shadow-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center gap-4">
          <div className="flex items-center gap-2">
            <Crown className="h-6 w-6 text-emerald-600" />
            <h1 className="text-xl font-bold text-slate-900">Admin Dashboard</h1>
          </div>
          <div className="flex-1" />
          <button
            onClick={loadStatsAndSettings}
            className="flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-800 transition-colors px-3 py-1.5 rounded-lg hover:bg-slate-100"
          >
            <RefreshCw className="h-4 w-4" /> Làm mới
          </button>
        </div>
        {/* Tabs */}
        <div className="max-w-7xl mx-auto px-4 sm:px-6 flex gap-1">
          {tabs.map(tab => (
            <button
              key={tab.id}
              id={`admin-tab-${tab.id}`}
              onClick={() => setActiveTab(tab.id)}
              className={`flex items-center gap-1.5 px-4 py-3 text-sm font-medium border-b-2 transition-all ${
                activeTab === tab.id
                  ? "border-emerald-500 text-emerald-700"
                  : "border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-200"
              }`}
            >
              <tab.icon className="h-4 w-4" />
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-8">
        {error && (
          <div className="mb-4 p-4 bg-red-50 border border-red-200 rounded-xl flex items-center gap-2 text-red-700">
            <AlertTriangle className="h-5 w-5 flex-shrink-0" />
            <p className="text-sm">{error}</p>
          </div>
        )}

        {/* ── Stats Tab ─────────────────────────────── */}
        {activeTab === "stats" && (
          <div>
            <SectionHeader title="Thống kê tổng quan" icon={TrendingUp} />
            {loading ? (
              <div className="flex items-center justify-center h-48">
                <Loader2 className="h-8 w-8 animate-spin text-emerald-500" />
              </div>
            ) : stats ? (
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                <StatCard label="Tổng users" value={stats.total_users} icon={Users} color="bg-blue-500" />
                <StatCard label="Tổng proposals" value={stats.total_proposals} icon={FileText} color="bg-violet-500"
                  sub={`${stats.done_proposals} thành công · ${stats.failed_proposals} thất bại`} />
                <StatCard label="Tỷ lệ thành công" value={`${stats.success_rate}%`} icon={TrendingUp} color="bg-emerald-500" />
                <StatCard label="Tổng venues" value={stats.total_venues} icon={MapPin} color="bg-orange-500" />
                <StatCard label="Tổ chức" value={stats.total_organizations} icon={Building2} color="bg-rose-500" />
                <StatCard label="Proposal thành công" value={stats.done_proposals} icon={CheckCircle2} color="bg-teal-500" />
                <StatCard label="Proposal thất bại" value={stats.failed_proposals} icon={XCircle} color="bg-red-400" />
                <StatCard label="Ticket hỗ trợ đang mở" value={stats.open_tickets} icon={LifeBuoy} color="bg-amber-500" />
              </div>
            ) : (
              <p className="text-slate-500">Không có dữ liệu.</p>
            )}
          </div>
        )}

        {/* ── AI Settings Tab ───────────────────────── */}
        {activeTab === "ai" && (
          <div className="max-w-2xl">
            <SectionHeader title="Cài đặt AI (realtime)" icon={Settings} />
            {loading ? (
              <div className="flex items-center justify-center h-48">
                <Loader2 className="h-8 w-8 animate-spin text-emerald-500" />
              </div>
            ) : (
              <div className="bg-white rounded-2xl p-6 shadow-sm border border-slate-100 space-y-5">
                {/* Gemini Model */}
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">Gemini Model</label>
                  <input
                    id="ai-gemini-model"
                    type="text"
                    value={aiDraft.gemini_model ?? ""}
                    onChange={e => setAiDraft(d => ({ ...d, gemini_model: e.target.value }))}
                    className="w-full px-3 py-2 border border-slate-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400"
                    placeholder="gemini-2.0-flash"
                  />
                </div>

                {/* Temperature */}
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Temperature: <span className="font-bold text-emerald-600">{aiDraft.llm_temperature ?? 0.7}</span>
                  </label>
                  <input
                    id="ai-temperature"
                    type="range"
                    min="0" max="2" step="0.05"
                    value={aiDraft.llm_temperature ?? 0.7}
                    onChange={e => setAiDraft(d => ({ ...d, llm_temperature: parseFloat(e.target.value) }))}
                    className="w-full accent-emerald-500"
                  />
                  <div className="flex justify-between text-xs text-slate-400 mt-0.5">
                    <span>0 (Chính xác)</span><span>2 (Sáng tạo)</span>
                  </div>
                </div>

                {/* Max venues */}
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Số venue tối đa/proposal: <span className="font-bold text-emerald-600">{aiDraft.max_venues_per_proposal ?? 5}</span>
                  </label>
                  <input
                    id="ai-max-venues"
                    type="range"
                    min="1" max="20" step="1"
                    value={aiDraft.max_venues_per_proposal ?? 5}
                    onChange={e => setAiDraft(d => ({ ...d, max_venues_per_proposal: parseInt(e.target.value) }))}
                    className="w-full accent-emerald-500"
                  />
                </div>

                {/* Use Mock LLM */}
                <div className="flex items-center justify-between p-3 bg-amber-50 border border-amber-200 rounded-xl">
                  <div>
                    <p className="text-sm font-medium text-amber-800">Mock LLM Mode</p>
                    <p className="text-xs text-amber-600">Bật để test không tốn Gemini quota</p>
                  </div>
                  <button
                    id="ai-mock-llm-toggle"
                    onClick={() => setAiDraft(d => ({ ...d, use_mock_llm: !d.use_mock_llm }))}
                    className="transition-colors"
                  >
                    {aiDraft.use_mock_llm
                      ? <ToggleRight className="h-8 w-8 text-amber-500" />
                      : <ToggleLeft className="h-8 w-8 text-slate-300" />
                    }
                  </button>
                </div>

                {/* System Prompt */}
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">System Prompt</label>
                  <textarea
                    id="ai-system-prompt"
                    rows={5}
                    value={aiDraft.system_prompt ?? ""}
                    onChange={e => setAiDraft(d => ({ ...d, system_prompt: e.target.value }))}
                    className="w-full px-3 py-2 border border-slate-200 rounded-lg text-sm resize-none focus:outline-none focus:ring-2 focus:ring-emerald-400 font-mono"
                    placeholder="You are BondAI..."
                  />
                </div>

                {/* Save */}
                {aiMsg && (
                  <div className={`flex items-center gap-2 p-3 rounded-lg text-sm ${
                    aiMsg.type === "ok"
                      ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                      : "bg-red-50 text-red-700 border border-red-200"
                  }`}>
                    {aiMsg.type === "ok" ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
                    {aiMsg.text}
                  </div>
                )}

                <button
                  id="ai-save-btn"
                  onClick={saveAiSettings}
                  disabled={aiSaving}
                  className="w-full flex items-center justify-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl transition-colors"
                >
                  {aiSaving ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
                  {aiSaving ? "Đang lưu..." : "Lưu cài đặt"}
                </button>
              </div>
            )}
          </div>
        )}

        {/* ── Users Tab ─────────────────────────────── */}
        {activeTab === "users" && (
          <div>
            <SectionHeader title={`Quản lý Users (${usersTotal})`} icon={Users} />
            {usersLoading ? (
              <div className="flex items-center justify-center h-48">
                <Loader2 className="h-8 w-8 animate-spin text-emerald-500" />
              </div>
            ) : (
              <div className="bg-white rounded-2xl shadow-sm border border-slate-100 overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-50 border-b border-slate-100">
                      <tr>
                        {["Email", "Họ tên", "Tổ chức", "Role", "Platform", "Trạng thái", "Exports", "Ngày tạo", ...(user.platform_role === "admin" ? [""] : [])].map((h, i) => (
                          <th key={`${h}-${i}`} className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-50">
                      {users.map(u => (
                        <tr key={u.id} className={`hover:bg-slate-50 transition-colors ${u.is_banned ? "opacity-60" : ""}`}>
                          <td className="px-4 py-3 font-medium text-slate-800">{u.email}</td>
                          <td className="px-4 py-3 text-slate-600">{u.full_name || "—"}</td>
                          <td className="px-4 py-3 text-slate-600">{u.org_name}</td>
                          <td className="px-4 py-3">
                            <select
                              id={`user-role-${u.id}`}
                              value={u.role}
                              onChange={e => changeRole(u.id, e.target.value)}
                              className="text-xs border border-slate-200 rounded-lg px-2 py-1 bg-white focus:outline-none focus:ring-1 focus:ring-emerald-400 cursor-pointer"
                            >
                              <option value="admin">admin</option>
                              <option value="hr">hr</option>
                              <option value="viewer">viewer</option>
                            </select>
                          </td>
                          <td className="px-4 py-3">
                            {user.platform_role === "admin" && u.id !== user.id ? (
                              <select
                                id={`user-platform-role-${u.id}`}
                                value={u.platform_role}
                                onChange={e => changePlatformRole(u.id, e.target.value)}
                                className="text-xs border border-slate-200 rounded-lg px-2 py-1 bg-white focus:outline-none focus:ring-1 focus:ring-emerald-400 cursor-pointer"
                              >
                                <option value="member">member</option>
                                <option value="moderator">moderator</option>
                                <option value="smod">smod</option>
                                <option value="admin">admin</option>
                              </select>
                            ) : (
                              <PlatformRoleBadge role={u.platform_role} />
                            )}
                          </td>
                          <td className="px-4 py-3">
                            {u.is_banned
                              ? <span className="text-xs bg-red-100 text-red-700 px-2 py-0.5 rounded-full font-medium">Đã chặn</span>
                              : <span className="text-xs bg-emerald-50 text-emerald-600 px-2 py-0.5 rounded-full">Hoạt động</span>
                            }
                          </td>
                          <td className="px-4 py-3 text-slate-500">{u.export_count}</td>
                          <td className="px-4 py-3 text-slate-400">{new Date(u.created_at).toLocaleDateString("vi-VN")}</td>
                          {user.platform_role === "admin" && (
                            <td className="px-4 py-3">
                              {u.id !== user.id && (
                                <div className="flex items-center gap-1">
                                  <button
                                    id={`user-ban-${u.id}`}
                                    onClick={() => toggleBan(u)}
                                    title={u.is_banned ? "Bỏ chặn" : "Chặn tài khoản"}
                                    className="p-1.5 text-slate-400 hover:text-amber-600 hover:bg-amber-50 rounded-lg transition-colors"
                                  >
                                    {u.is_banned ? <ToggleLeft className="h-4 w-4" /> : <ToggleRight className="h-4 w-4" />}
                                  </button>
                                  <button
                                    id={`user-delete-${u.id}`}
                                    onClick={() => deleteUser(u)}
                                    title="Xóa tài khoản"
                                    className="p-1.5 text-slate-400 hover:text-red-500 hover:bg-red-50 rounded-lg transition-colors"
                                  >
                                    <Trash2 className="h-4 w-4" />
                                  </button>
                                </div>
                              )}
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pagination
                  page={usersPage}
                  total={usersTotal}
                  pageSize={15}
                  onPrev={() => loadUsers(usersPage - 1)}
                  onNext={() => loadUsers(usersPage + 1)}
                />
              </div>
            )}
          </div>
        )}

        {/* ── Venues Tab ────────────────────────────── */}
        {activeTab === "venues" && (
          <div>
            <div className="flex items-center justify-between mb-4 gap-3">
              <SectionHeader title={`Quản lý Venues (${venuesTotal})`} icon={MapPin} />
              <div className="relative w-64">
                <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400" />
                <input
                  id="venues-search"
                  type="text"
                  value={venuesSearch}
                  onChange={e => setVenuesSearch(e.target.value)}
                  placeholder="Tìm theo tên, thành phố, địa chỉ..."
                  className="w-full text-xs border border-slate-200 rounded-lg pl-8 pr-3 py-1.5 bg-white focus:outline-none focus:ring-1 focus:ring-emerald-400"
                />
              </div>
            </div>
            {venuesLoading ? (
              <div className="flex items-center justify-center h-48">
                <Loader2 className="h-8 w-8 animate-spin text-emerald-500" />
              </div>
            ) : (
              <div className="bg-white rounded-2xl shadow-sm border border-slate-100 overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-50 border-b border-slate-100">
                      <tr>
                        {["Tên", "Thành phố", "Rating", "Partner", "Quality", "Ngày tạo", ""].map(h => (
                          <th key={h} className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-50">
                      {venues.length === 0 && (
                        <tr>
                          <td colSpan={7} className="px-4 py-10 text-center text-slate-400">
                            {venuesSearch ? `Không tìm thấy venue nào khớp với "${venuesSearch}".` : "Chưa có venue nào."}
                          </td>
                        </tr>
                      )}
                      {venues.map(v => (
                        <tr key={v.id} className="hover:bg-slate-50 transition-colors">
                          <td className="px-4 py-3 font-medium text-slate-800 max-w-[200px] truncate">{v.name}</td>
                          <td className="px-4 py-3 text-slate-600">{v.city}</td>
                          <td className="px-4 py-3 text-slate-600">{v.avg_rating ? `⭐ ${v.avg_rating}` : "—"}</td>
                          <td className="px-4 py-3">
                            {v.is_partner
                              ? <span className="text-xs bg-emerald-100 text-emerald-700 px-2 py-0.5 rounded-full font-medium">Partner</span>
                              : <span className="text-xs bg-slate-100 text-slate-500 px-2 py-0.5 rounded-full">Thường</span>
                            }
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-1">
                              <div className="w-16 h-1.5 bg-slate-200 rounded-full overflow-hidden">
                                <div
                                  className="h-full bg-emerald-500 rounded-full"
                                  style={{ width: `${v.data_quality_score * 100}%` }}
                                />
                              </div>
                              <span className="text-xs text-slate-400">{Math.round(v.data_quality_score * 100)}%</span>
                            </div>
                          </td>
                          <td className="px-4 py-3 text-slate-400">{new Date(v.created_at).toLocaleDateString("vi-VN")}</td>
                          <td className="px-4 py-3">
                            <button
                              id={`venue-delete-${v.id}`}
                              onClick={() => deleteVenue(v.id)}
                              className="p-1.5 text-slate-400 hover:text-red-500 hover:bg-red-50 rounded-lg transition-colors"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pagination
                  page={venuesPage}
                  total={venuesTotal}
                  pageSize={15}
                  onPrev={() => loadVenues(venuesPage - 1, venuesSearch)}
                  onNext={() => loadVenues(venuesPage + 1, venuesSearch)}
                />
              </div>
            )}
          </div>
        )}

        {/* ── Tickets Tab ───────────────────────────── */}
        {activeTab === "tickets" && (
          <div>
            <div className="flex items-center justify-between mb-4">
              <SectionHeader title={`Ticket hỗ trợ (${ticketsTotal})`} icon={LifeBuoy} />
              <select
                id="tickets-status-filter"
                value={ticketsStatusFilter}
                onChange={e => { setTicketsStatusFilter(e.target.value); loadTickets(1, e.target.value); }}
                className="text-xs border border-slate-200 rounded-lg px-2 py-1.5 bg-white focus:outline-none focus:ring-1 focus:ring-emerald-400 cursor-pointer"
              >
                <option value="">Tất cả trạng thái</option>
                <option value="open">Mới</option>
                <option value="in_progress">Đang xử lý</option>
                <option value="resolved">Đã xử lý</option>
              </select>
            </div>
            {ticketsLoading ? (
              <div className="flex items-center justify-center h-48">
                <Loader2 className="h-8 w-8 animate-spin text-emerald-500" />
              </div>
            ) : tickets.length === 0 ? (
              <div className="bg-white rounded-2xl shadow-sm border border-slate-100 p-10 text-center text-slate-400 text-sm">
                Chưa có ticket hỗ trợ nào.
              </div>
            ) : (
              <div className="space-y-3">
                {tickets.map(t => (
                  <div key={t.id} className="bg-white rounded-2xl shadow-sm border border-slate-100 p-4">
                    <div className="flex items-start justify-between gap-3 mb-2">
                      <div>
                        <p className="font-semibold text-slate-800 text-sm">{t.summary}</p>
                        <p className="text-xs text-slate-400 mt-0.5">
                          {t.reporter_name || t.reporter_email || "Khách (chưa đăng nhập)"}
                          {t.page_context ? ` · ${t.page_context}` : ""}
                          {" · "}{new Date(t.created_at).toLocaleString("vi-VN")}
                        </p>
                      </div>
                      <select
                        id={`ticket-status-${t.id}`}
                        value={t.status}
                        onChange={e => changeTicketStatus(t.id, e.target.value)}
                        className={`flex-shrink-0 text-xs font-semibold border rounded-full px-2.5 py-1 cursor-pointer focus:outline-none focus:ring-1 focus:ring-emerald-400 ${
                          t.status === "resolved" ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                          : t.status === "in_progress" ? "bg-amber-50 text-amber-700 border-amber-200"
                          : "bg-red-50 text-red-700 border-red-200"
                        }`}
                      >
                        <option value="open">Mới</option>
                        <option value="in_progress">Đang xử lý</option>
                        <option value="resolved">Đã xử lý</option>
                      </select>
                    </div>
                    <p className="text-sm text-slate-600 whitespace-pre-wrap">{t.description}</p>
                  </div>
                ))}
                <Pagination
                  page={ticketsPage}
                  total={ticketsTotal}
                  pageSize={15}
                  onPrev={() => loadTickets(ticketsPage - 1, ticketsStatusFilter)}
                  onNext={() => loadTickets(ticketsPage + 1, ticketsStatusFilter)}
                />
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ─── Pagination ───────────────────────────────────────────────────────────────

function Pagination({
  page, total, pageSize, onPrev, onNext,
}: {
  page: number; total: number; pageSize: number;
  onPrev: () => void; onNext: () => void;
}) {
  const totalPages = Math.ceil(total / pageSize);
  if (totalPages <= 1) return null;
  return (
    <div className="flex items-center justify-between px-4 py-3 border-t border-slate-100">
      <p className="text-xs text-slate-500">
        Trang {page}/{totalPages} · {total} mục
      </p>
      <div className="flex gap-1">
        <button
          onClick={onPrev}
          disabled={page <= 1}
          className="p-1.5 rounded-lg hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
        <button
          onClick={onNext}
          disabled={page >= totalPages}
          className="p-1.5 rounded-lg hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
