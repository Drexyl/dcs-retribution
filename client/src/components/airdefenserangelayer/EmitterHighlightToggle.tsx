import { setHighlightEmitters } from "../../api/mapSlice";
import { useAppDispatch } from "../../app/hooks";
import { useEffect } from "react";

/** Highlights radar emitters and their rings on hover, for as long as it's mounted. */
export default function EmitterHighlightToggle() {
  const dispatch = useAppDispatch();
  useEffect(() => {
    dispatch(setHighlightEmitters(true));
    return () => {
      dispatch(setHighlightEmitters(false));
    };
  }, [dispatch]);
  return null;
}
