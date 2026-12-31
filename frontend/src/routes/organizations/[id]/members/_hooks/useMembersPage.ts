"use client";

import { useEffect, useState, useCallback, type MouseEvent } from "react";
import { useParams } from "next/navigation";
import { useAuth } from "@/contexts/auth-context";
import { useOrganization } from "@/hooks/useOrganization";
import { organizationService } from "@/services/service-factory";
import { toast } from "sonner";
import type {
  Organization,
  TeamMember,
  MemberRole,
} from "@/types/collaboration";

interface Invite {
  /** The id of its notice: its own, because a closing notice drops updates. */
  id: string;
  /** Saved without its email, or failed after an unsent request. */
  unsent: boolean;
  /** Settles with its last request. */
  done: Promise<void>;
}
/**
 * The invite sent last to each address. Kept outside the hook because an
 * unsent invite's notice outlives the page.
 */
const latestInvites = new Map<string, Invite>();
let inviteCount = 0;

export function useMembersPage() {
  const params = useParams();
  const orgId = params?.id as string;

  const { user, loading: authLoading } = useAuth();
  const {
    switchOrg,
    members,
    getMembers,
    inviteMember,
    updateMemberRole,
    removeMember,
  } = useOrganization();

  const [organization, setOrganization] = useState<Organization | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!orgId || !user) return;

    const loadData = async () => {
      setLoading(true);
      try {
        await switchOrg(orgId);
        const org = await organizationService.getOrganization(orgId);
        setOrganization(org);
        await getMembers(orgId);
      } catch (err) {
        console.error("Failed to load organization:", err);
        toast.error("Failed to load organization");
      } finally {
        setLoading(false);
      }
    };

    loadData();
  }, [orgId, user, switchOrg, getMembers]);

  const isOwner = organization?.owner_id === user?.id;
  const canManageMembers = isOwner;

  const handleInvite = useCallback(
    async (email: string, role: MemberRole) => {
      if (!email || !orgId) return;
      const address = `${orgId}:${email.trim().toLowerCase()}`;
      const previous = latestInvites.get(address);
      const invite: Invite = {
        id: `invite:${++inviteCount}`,
        unsent: false,
        done: previous?.done ?? Promise.resolve(),
      };
      // The earlier invite ends here, not when this one is saved: the server
      // can save a role and its answer still be lost, and "Send again" would
      // then restore the earlier role.
      latestInvites.set(address, invite);
      if (previous?.unsent) toast.dismiss(previous.id);
      const isLatest = () => latestInvites.get(address) === invite;

      const send = async () => {
        const invitation = await inviteMember(orgId, email, role);
        const wasUnsent = invite.unsent;
        invite.unsent = !invitation.email_sent;
        if (!isLatest()) return;
        if (invitation.email_sent) {
          if (wasUnsent) toast.dismiss(invite.id);
          toast.success(`Invitation sent to ${email}`);
          return;
        }
        toast.warning("Invitation saved, but the email was not sent", {
          ...retry,
          description: email,
        });
      };
      // One request at a time for each address, so that the server saves the
      // role chosen last.
      const enqueue = () => (invite.done = invite.done.then(send, send));
      const offerRetry = (err: unknown) => {
        invite.unsent = true;
        if (!isLatest()) return;
        console.error("Failed to send the invitation again:", err);
        toast.error(`Failed to send the invitation to ${email}`, {
          ...retry,
          description: err instanceof Error ? err.message : undefined,
        });
      };
      // The page lists no invitations, so the toast is the only record of
      // the unsent one: it stays until it is used or closed.
      const retry = {
        id: invite.id,
        duration: Infinity,
        closeButton: true,
        action: {
          label: "Send again",
          // Inviting the same address again renews the invitation and
          // sends its email again.
          onClick: (event: MouseEvent) => {
            // A later invite has replaced this one, and its notice is closing.
            if (!isLatest()) return;
            // Keep the toast open, to show the progress and then the result.
            event.preventDefault();
            toast.loading("Sending the invitation again", {
              id: invite.id,
              description: email,
              duration: Infinity,
              // The button stays, so that keyboard focus stays on it.
              action: {
                label: "Sending…",
                onClick: (pending: MouseEvent) => pending.preventDefault(),
              },
            });
            enqueue().catch(offerRetry);
          },
        },
      };
      try {
        await enqueue();
      } catch (err) {
        // The notice this invite replaced was the only record of an unsent one.
        if (previous?.unsent) offerRetry(err);
        throw err;
      }
    },
    [orgId, inviteMember]
  );

  const handleUpdateRole = useCallback(
    async (member: TeamMember, newRole: MemberRole) => {
      if (!orgId) return;
      await updateMemberRole(orgId, member.user_id, newRole);
      toast.success("Member role updated successfully");
      await getMembers(orgId);
    },
    [orgId, updateMemberRole, getMembers]
  );

  const handleRemove = useCallback(
    async (member: TeamMember) => {
      if (!orgId) return;
      await removeMember(orgId, member.user_id);
      toast.success("Member removed successfully");
      await getMembers(orgId);
    },
    [orgId, removeMember, getMembers]
  );

  return {
    user,
    authLoading,
    loading,
    organization,
    members,
    canManageMembers,
    handleInvite,
    handleUpdateRole,
    handleRemove,
  };
}
