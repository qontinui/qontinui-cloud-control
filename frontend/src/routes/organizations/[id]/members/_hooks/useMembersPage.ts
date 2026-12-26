"use client";

import { useEffect, useState, useCallback } from "react";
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
      const send = async () => {
        const invitation = await inviteMember(orgId, email, role);
        if (invitation.email_sent) {
          toast.success(`Invitation sent to ${email}`);
          return;
        }
        toast.warning("Invitation saved, but the email was not sent", {
          description: email,
          action: {
            label: "Send again",
            // Inviting the same address again renews the invitation and
            // sends its email again.
            onClick: () => {
              send().catch((err: unknown) => {
                console.error("Failed to send the invitation again:", err);
                toast.error(`Failed to send the invitation to ${email}`);
              });
            },
          },
        });
      };
      await send();
      await getMembers(orgId);
    },
    [orgId, inviteMember, getMembers]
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
