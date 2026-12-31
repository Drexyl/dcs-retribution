import { selectHost } from "../../api/campaignSlice";
import { useAppSelector } from "../../app/hooks";
import { useState } from "react";

/** Something about the campaign or its file that the admin should know. */
export default function HostNotice() {
  const notice = useAppSelector(selectHost)?.notice ?? null;
  const [dismissed, setDismissed] = useState<string | null>(null);
  if (notice === null || notice === dismissed) {
    return null;
  }
  return (
    <div className="host-notice warn" role="status">
      <span>{notice}</span>
      <button className="small" onClick={() => setDismissed(notice)}>
        Dismiss
      </button>
    </div>
  );
}
