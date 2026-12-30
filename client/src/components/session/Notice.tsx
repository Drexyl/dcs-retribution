import { noticeDismissed, selectNotice } from "../../api/sessionSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { useEffect } from "react";

const NOTICE_MS = 8000;

export default function Notice() {
  const dispatch = useAppDispatch();
  const notice = useAppSelector(selectNotice);

  useEffect(() => {
    if (notice === null) {
      return;
    }
    const timer = setTimeout(() => dispatch(noticeDismissed()), NOTICE_MS);
    return () => clearTimeout(timer);
  }, [dispatch, notice]);

  if (notice === null) {
    return null;
  }
  return (
    <div className="notice" role="alert">
      {notice}
      <button onClick={() => dispatch(noticeDismissed())}>Dismiss</button>
    </div>
  );
}
