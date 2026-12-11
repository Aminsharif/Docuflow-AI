import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export default function NotificationsSettingsPage() {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Notifications</CardTitle>
        <CardDescription>
          Transactional email is sent to the verified address on your profile.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm text-muted-foreground">
        <p>
          Verification, password reset and invitation emails are sent when those
          actions are requested.
        </p>
        <p>
          Per-user digest and alert preferences are not configurable yet. This
          page intentionally does not show controls that would not persist.
        </p>
      </CardContent>
    </Card>
  );
}
