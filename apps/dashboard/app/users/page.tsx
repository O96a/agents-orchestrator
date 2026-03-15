"use client";

/**
 * app/users/page.tsx — User management: user table, create dialog, edit permissions, deactivate.
 * Phase 5, Task 5.11
 */

import { useEffect, useState, useCallback } from "react";
import { toast } from "sonner";
import { Plus, Users, Edit2, UserX, Key, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

// ── Types ──────────────────────────────────────────────────────────────────────

interface UserRecord {
  id: string;
  email: string;
  display_name: string;
  role: string;
  status: string;
  last_login_at: string | null;
  created_at: string;
}

type Role = "admin" | "operator" | "user";

// ── Role badge ─────────────────────────────────────────────────────────────────

const ROLE_COLORS: Record<string, string> = {
  admin: "bg-red-900 text-red-300",
  operator: "bg-blue-900 text-blue-300",
  user: "bg-gray-700 text-gray-400",
};

const STATUS_COLORS: Record<string, string> = {
  active: "bg-green-900 text-green-300",
  suspended: "bg-yellow-900 text-yellow-300",
  deactivated: "bg-gray-700 text-gray-500",
};

function Badge({ text, color }: { text: string; color: string }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-medium uppercase ${color}`}>{text}</span>
  );
}

// ── Create user dialog ─────────────────────────────────────────────────────────

function CreateUserDialog({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const [form, setForm] = useState({ email: "", display_name: "", password: "", role: "user" as Role });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await apiFetch("/users", {
        method: "POST",
        body: JSON.stringify(form),
      });
      toast.success(`User ${form.email} created`);
      onCreated();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70">
      <div className="bg-gray-900 border border-gray-700 rounded-xl w-full max-w-md mx-4 p-6">
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-lg font-bold text-white">Create User</h2>
          <button onClick={onClose} className="text-gray-500 hover:text-white"><X size={18} /></button>
        </div>

        <form onSubmit={submit} className="space-y-4">
          {error && (
            <div className="px-4 py-3 bg-red-950 border border-red-800 text-red-300 rounded-lg text-sm">{error}</div>
          )}

          <div>
            <label className="text-xs text-gray-400 block mb-1">Email</label>
            <input
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label className="text-xs text-gray-400 block mb-1">Display Name</label>
            <input
              required
              value={form.display_name}
              onChange={(e) => setForm((f) => ({ ...f, display_name: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label className="text-xs text-gray-400 block mb-1">Password (min 8 chars)</label>
            <input
              type="password"
              required
              minLength={8}
              value={form.password}
              onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label className="text-xs text-gray-400 block mb-1">Role</label>
            <select
              value={form.role}
              onChange={(e) => setForm((f) => ({ ...f, role: e.target.value as Role }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
            >
              <option value="user">User (read-only)</option>
              <option value="operator">Operator (can manage agents)</option>
              <option value="admin">Admin (full access)</option>
            </select>
          </div>

          <div className="flex gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 py-2 bg-gray-700 hover:bg-gray-600 text-white rounded-lg text-sm transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="flex-1 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-sm transition-colors disabled:opacity-50"
            >
              {saving ? "Creating…" : "Create User"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Edit role dialog ───────────────────────────────────────────────────────────

function EditRoleDialog({ user, onClose, onUpdated }: { user: UserRecord; onClose: () => void; onUpdated: () => void }) {
  const [role, setRole] = useState<string>(user.role);
  const [status, setStatus] = useState<string>(user.status);
  const [saving, setSaving] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiFetch(`/users/${user.id}`, {
        method: "PATCH",
        body: JSON.stringify({ role, status }),
      });
      toast.success("User updated");
      onUpdated();
      onClose();
    } catch (err) {
      toast.error("Update failed", { description: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70">
      <div className="bg-gray-900 border border-gray-700 rounded-xl w-full max-w-sm mx-4 p-6">
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-lg font-bold text-white">Edit {user.display_name}</h2>
          <button onClick={onClose} className="text-gray-500 hover:text-white"><X size={18} /></button>
        </div>

        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className="text-xs text-gray-400 block mb-1">Role</label>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
            >
              <option value="user">User</option>
              <option value="operator">Operator</option>
              <option value="admin">Admin</option>
            </select>
          </div>

          <div>
            <label className="text-xs text-gray-400 block mb-1">Status</label>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
            >
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
              <option value="deactivated">Deactivated</option>
            </select>
          </div>

          <div className="flex gap-3 pt-2">
            <button type="button" onClick={onClose} className="flex-1 py-2 bg-gray-700 hover:bg-gray-600 text-white rounded-lg text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="flex-1 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-sm disabled:opacity-50">
              {saving ? "Saving…" : "Save"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────────

export default function UsersPage() {
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [editUser, setEditUser] = useState<UserRecord | null>(null);

  const loadUsers = useCallback(async () => {
    try {
      const data = await apiFetch<UserRecord[]>("/users");
      setUsers(data);
    } catch (err) {
      toast.error("Failed to load users", { description: err instanceof Error ? err.message : String(err) });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadUsers(); }, [loadUsers]);

  const deactivate = async (user: UserRecord) => {
    if (!confirm(`Deactivate ${user.display_name}? They will lose access.`)) return;
    try {
      await apiFetch(`/users/${user.id}`, { method: "DELETE" });
      toast.success(`${user.display_name} deactivated`);
      await loadUsers();
    } catch (err) {
      toast.error("Deactivate failed", { description: err instanceof Error ? err.message : String(err) });
    }
  };

  const activeCount = users.filter((u) => u.status === "active").length;
  const adminCount = users.filter((u) => u.role === "admin").length;

  return (
    <AppShell>
      <div className="p-8 max-w-6xl mx-auto">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <Users size={20} className="text-gray-400" />
            <div>
              <h1 className="text-2xl font-bold text-white">User Management</h1>
              <p className="text-sm text-gray-400 mt-0.5">
                {users.length} total · {activeCount} active · {adminCount} admin
              </p>
            </div>
          </div>
          <button
            onClick={() => setShowCreate(true)}
            className="flex items-center gap-1.5 text-sm px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition-colors"
          >
            <Plus size={14} />
            Create User
          </button>
        </div>

        {/* User table */}
        {loading ? (
          <div className="space-y-2">
            {[1, 2, 3].map((i) => <div key={i} className="h-14 bg-gray-900 rounded-xl animate-pulse" />)}
          </div>
        ) : users.length === 0 ? (
          <div className="py-16 border border-dashed border-gray-700 rounded-xl text-center">
            <Users size={40} className="mx-auto text-gray-700 mb-3" />
            <p className="text-gray-500">No users found.</p>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-gray-800">
            <table className="w-full text-left">
              <thead>
                <tr className="bg-gray-900 border-b border-gray-800">
                  {["User", "Email", "Role", "Status", "Last Login", "Actions"].map((h) => (
                    <th key={h} className="py-3 px-4 text-xs text-gray-500 uppercase font-medium tracking-wider">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} className="border-b border-gray-800 hover:bg-gray-800/40 transition-colors">
                    <td className="py-3 px-4">
                      <p className="text-white font-medium text-sm">{u.display_name}</p>
                      <p className="text-xs text-gray-500 font-mono">{u.id.slice(0, 8)}…</p>
                    </td>
                    <td className="py-3 px-4 text-sm text-gray-300">{u.email}</td>
                    <td className="py-3 px-4">
                      <Badge text={u.role} color={ROLE_COLORS[u.role] ?? "bg-gray-700 text-gray-400"} />
                    </td>
                    <td className="py-3 px-4">
                      <Badge text={u.status} color={STATUS_COLORS[u.status] ?? "bg-gray-700 text-gray-400"} />
                    </td>
                    <td className="py-3 px-4 text-sm text-gray-400">
                      {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "Never"}
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex gap-1">
                        <button
                          onClick={() => setEditUser(u)}
                          title="Edit role / status"
                          className="p-1.5 rounded bg-gray-800 hover:bg-gray-700 text-gray-400 hover:text-white transition-colors"
                        >
                          <Edit2 size={12} />
                        </button>
                        {u.status !== "deactivated" && (
                          <button
                            onClick={() => deactivate(u)}
                            title="Deactivate user"
                            className="p-1.5 rounded bg-gray-800 hover:bg-red-900 text-gray-400 hover:text-red-300 transition-colors"
                          >
                            <UserX size={12} />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {showCreate && (
        <CreateUserDialog onClose={() => setShowCreate(false)} onCreated={loadUsers} />
      )}
      {editUser && (
        <EditRoleDialog user={editUser} onClose={() => setEditUser(null)} onUpdated={loadUsers} />
      )}
    </AppShell>
  );
}
