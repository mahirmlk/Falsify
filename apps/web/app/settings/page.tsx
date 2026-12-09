"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Plus, RotateCcw, ScrollText, Users } from "lucide-react";
import { useAuth } from "@/components/providers";
import {
  CopyButton,
  EmptyState,
  ErrorState,
  FormError,
  LoadingState,
  MetaGrid,
  PageHeader,
  UnauthorizedState,
} from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api";
import { fmtDate, shortId } from "@/lib/format";

const ROLES = ["viewer", "editor", "owner", "auditor"] as const;

export default function SettingsPage() {
  const { tenantId, role, me } = useAuth();
  const queryClient = useQueryClient();
  const isOwner = role === "owner";
  const canEdit = role === "owner" || role === "editor";

  const [memberEmail, setMemberEmail] = React.useState("");
  const [memberRole, setMemberRole] = React.useState<string>("viewer");
  const [memberError, setMemberError] = React.useState<unknown>(null);
  const [newKey, setNewKey] = React.useState<string | null>(null);
  const [keyError, setKeyError] = React.useState<unknown>(null);
  const [seedNote, setSeedNote] = React.useState<string | null>(null);

  const membersQuery = useQuery({
    queryKey: ["members", tenantId],
    queryFn: () => api.listMembers(tenantId),
    enabled: !!tenantId,
  });
  const keysQuery = useQuery({
    queryKey: ["apiKeys", tenantId],
    queryFn: () => api.listApiKeys(),
    enabled: !!tenantId,
  });
  const auditQuery = useQuery({
    queryKey: ["audit", tenantId],
    queryFn: () => api.listAudit(),
    enabled: !!tenantId && (role === "owner" || role === "auditor"),
    retry: false,
  });

  const addMember = useMutation({
    mutationFn: () => api.addMember(tenantId, memberEmail.trim(), memberRole),
    onSuccess: () => {
      setMemberError(null);
      setMemberEmail("");
      queryClient.invalidateQueries({ queryKey: ["members"] });
    },
    onError: (err) => setMemberError(err),
  });

  const createKey = useMutation({
    mutationFn: () => api.createApiKey(),
    onSuccess: (created) => {
      setKeyError(null);
      setNewKey(created.api_key);
      queryClient.invalidateQueries({ queryKey: ["apiKeys"] });
    },
    onError: (err) => setKeyError(err),
  });

  const revokeKey = useMutation({
    mutationFn: (id: string) => api.revokeApiKey(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["apiKeys"] }),
    onError: (err) => setKeyError(err),
  });

  async function seedDemo() {
    setSeedNote(null);
    setKeyError(null);
    // The demo seed endpoint is editor-gated server-side; surface its
    // result count rather than assuming anything was created.
    try {
      const body = await api.seedDemo();
      setSeedNote(
        `Demo seed complete: ${body.agents_created} agent(s) created, ${body.scenarios_created} scenario(s) created, ${body.scenarios_skipped} skipped (already present or invalid).`,
      );
      queryClient.invalidateQueries();
    } catch (err) {
      setKeyError(err);
    }
  }

  const auditForbidden =
    auditQuery.isError && auditQuery.error instanceof ApiError && auditQuery.error.status === 403;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings"
        description="Workspace members, API keys and audit trail. Secrets are shown once at creation and stored only as hashes."
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Workspace</CardTitle>
        </CardHeader>
        <CardContent>
          {me ? (
            <MetaGrid
              items={[
                { label: "Workspace", value: me.tenant.name },
                { label: "Tenant ID", value: <span className="font-mono text-xs">{me.tenant.id}</span> },
                { label: "Signed in as", value: me.user.email },
                { label: "Your role", value: <Badge variant="secondary">{role}</Badge> },
                { label: "Auth kind", value: me.auth_kind || "session" },
              ]}
            />
          ) : (
            <LoadingState message="Loading workspace…" />
          )}
          <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
            Trial quotas, concurrency caps and retention are enforced server-side from deployment
            configuration; the API does not expose their numeric values to this page, so none are shown.
          </p>
          {canEdit ? (
            <div className="mt-3">
              <Button variant="outline" size="sm" onClick={seedDemo}>
                <RotateCcw className="h-4 w-4" aria-hidden="true" /> Seed demo agents and benchmark scenarios
              </Button>
              {seedNote ? <p role="status" className="mt-2 text-sm text-emerald-700 dark:text-emerald-300">{seedNote}</p> : null}
            </div>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Users className="h-4 w-4" aria-hidden="true" /> Members
          </CardTitle>
          <CardDescription>Roles: owner, editor, viewer, auditor. Only owners can add members.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {membersQuery.isPending ? (
            <LoadingState message="Loading members…" />
          ) : membersQuery.isError ? (
            <ErrorState error={membersQuery.error} onRetry={() => membersQuery.refetch()} />
          ) : (membersQuery.data?.members || []).length === 0 ? (
            <EmptyState title="No members" description="Memberships appear here once users join this workspace." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Email</TableHead>
                  <TableHead>Name</TableHead>
                  <TableHead>Role</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(membersQuery.data?.members || []).map((m) => (
                  <TableRow key={m.id}>
                    <TableCell>{m.email || "—"}</TableCell>
                    <TableCell>{m.name || "—"}</TableCell>
                    <TableCell>
                      <Badge variant="secondary">{m.role}</Badge>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}

          {isOwner ? (
            <form
              className="flex flex-wrap items-end gap-2 border-t border-slate-200 pt-3 dark:border-slate-800"
              onSubmit={(e) => {
                e.preventDefault();
                setMemberError(null);
                addMember.mutate();
              }}
            >
              <div className="min-w-52 flex-1 space-y-1.5">
                <Label htmlFor="member-email">Add existing user by email</Label>
                <Input
                  id="member-email"
                  type="email"
                  required
                  value={memberEmail}
                  onChange={(e) => setMemberEmail(e.target.value)}
                  placeholder="teammate@example.com"
                />
              </div>
              <div className="w-40 space-y-1.5">
                <Label htmlFor="member-role">Role</Label>
                <NativeSelect id="member-role" value={memberRole} onChange={(e) => setMemberRole(e.target.value)}>
                  {ROLES.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </NativeSelect>
              </div>
              <Button type="submit" size="sm" disabled={addMember.isPending || !memberEmail.trim()}>
                <Plus className="h-4 w-4" aria-hidden="true" /> Add member
              </Button>
            </form>
          ) : null}
          <FormError error={memberError} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <KeyRound className="h-4 w-4" aria-hidden="true" /> API keys
          </CardTitle>
          <CardDescription>
            Keys authenticate machine clients (SDK/CLI). The plaintext is shown once; only its hash is stored.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {canEdit ? (
            <Button
              size="sm"
              disabled={createKey.isPending}
              onClick={() => {
                setNewKey(null);
                createKey.mutate();
              }}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              {createKey.isPending ? "Creating…" : "Create API key"}
            </Button>
          ) : (
            <UnauthorizedState message="Viewers cannot create API keys." />
          )}
          {newKey ? (
            <div role="alert" className="space-y-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-200">
              <p className="font-medium">Store this key now — it will not be shown again.</p>
              <p className="break-all font-mono text-xs">{newKey}</p>
              <CopyButton text={newKey} label="Copy key" />
            </div>
          ) : null}
          <FormError error={keyError} />

          {keysQuery.isPending ? (
            <LoadingState message="Loading API keys…" />
          ) : keysQuery.isError ? (
            <ErrorState error={keysQuery.error} onRetry={() => keysQuery.refetch()} />
          ) : (keysQuery.data?.api_keys || []).length === 0 ? (
            <EmptyState title="No API keys" description="Create one above for SDK or CI access." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Prefix</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Created</TableHead>
                  <TableHead>Last used</TableHead>
                  <TableHead>Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(keysQuery.data?.api_keys || []).map((k) => (
                  <TableRow key={k.id}>
                    <TableCell className="font-mono text-xs">{k.prefix}…</TableCell>
                    <TableCell>
                      {k.revoked ? <Badge variant="destructive">revoked</Badge> : <Badge variant="success">active</Badge>}
                    </TableCell>
                    <TableCell>{fmtDate(k.created_at)}</TableCell>
                    <TableCell>{fmtDate(k.last_used_at)}</TableCell>
                    <TableCell>
                      {!k.revoked && canEdit ? (
                        <Button variant="outline" size="sm" disabled={revokeKey.isPending} onClick={() => revokeKey.mutate(k.id)}>
                          Revoke
                        </Button>
                      ) : (
                        <span className="text-xs text-slate-400">—</span>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ScrollText className="h-4 w-4" aria-hidden="true" /> Audit trail
          </CardTitle>
          <CardDescription>
            Owner and auditor roles only. Reference: {shortId(tenantId, 12)}.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {role !== "owner" && role !== "auditor" ? (
            <UnauthorizedState message="The audit trail is visible to owners and auditors only." />
          ) : auditQuery.isPending ? (
            <LoadingState message="Loading audit events…" />
          ) : auditForbidden ? (
            <UnauthorizedState />
          ) : auditQuery.isError ? (
            <ErrorState error={auditQuery.error} onRetry={() => auditQuery.refetch()} />
          ) : (auditQuery.data?.audit_events || []).length === 0 ? (
            <EmptyState title="No audit events" description="Auditable actions in this workspace will appear here." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>When</TableHead>
                  <TableHead>Operation</TableHead>
                  <TableHead>Target</TableHead>
                  <TableHead>Decision</TableHead>
                  <TableHead>Request</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(auditQuery.data?.audit_events || []).map((a) => (
                  <TableRow key={a.id}>
                    <TableCell className="whitespace-nowrap text-xs">{fmtDate(a.created_at)}</TableCell>
                    <TableCell className="font-mono text-xs">{a.operation}</TableCell>
                    <TableCell className="font-mono text-xs">{shortId(a.target, 16)}</TableCell>
                    <TableCell>
                      <Badge variant={a.decision === "allow" ? "success" : "destructive"}>{a.decision}</Badge>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400">{shortId(a.request_id, 10)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
