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
      // One toast for each address, so that a later invite replaces the notice
      // of an earlier one, whose "Send again" would restore the earlier role.
      const id = `invite:${orgId}:${email.trim().toLowerCase()}`;
      const send = async () => {
        const invitation = await inviteMember(orgId, email, role);
        if (invitation.email_sent) {
          toast.dismiss(id);
          toast.success(`Invitation sent to ${email}`);
          return;
        }
        toast.warning("Invitation saved, but the email was not sent", {
          ...retry,
          description: email,
        });
      };
      // The page lists no invitations, so the toast is the only record of
      // the unsent one: it stays until it is used or closed.
      const retry = {
        id,
        duration: Infinity,
        closeButton: true,
        action: {
          label: "Send again",
          // Inviting the same address again renews the invitation and
          // sends its email again.
          onClick: (event: MouseEvent) => {
            // Keep the toast open, to show the progress and then the result.
            event.preventDefault();
            toast.loading("Sending the invitation again", {
              id,
              description: email,
              duration: Infinity,
              action: undefined,
            });
            send().catch((err: unknown) => {
              console.error("Failed to send the invitation again:", err);
              toast.error(`Failed to send the invitation to ${email}`, {
                ...retry,
                description: err instanceof Error ? err.message : undefined,
              });
            });
          },
        },
      };
      await send();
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
