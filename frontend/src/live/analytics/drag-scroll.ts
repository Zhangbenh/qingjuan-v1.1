import { ref, type Ref } from "vue";

export function useDragScroll(scroller: Ref<HTMLElement | undefined>, axis: "x" | "y") {
  const dragging = ref(false);
  const position = axis === "x" ? "scrollLeft" : "scrollTop";
  const coordinate = axis === "x" ? "clientX" : "clientY";
  const viewport = axis === "x" ? "clientWidth" : "clientHeight";
  const extent = axis === "x" ? "scrollWidth" : "scrollHeight";
  let start: { pointer: number; coordinate: number; scroll: number } | undefined;
  let suppressClick = false;

  function startDrag(event: PointerEvent) {
    if (event.button === 0) suppressClick = false;
    if (event.pointerType !== "mouse" || event.button !== 0) return;
    const element = scroller.value;
    if (!element || element[extent] <= element[viewport]) return;
    start = { pointer: event.pointerId, coordinate: event[coordinate], scroll: element[position] };
  }

  function endDrag(event: PointerEvent) {
    if (start?.pointer !== event.pointerId) return;
    start = undefined;
    if (!dragging.value) return;
    dragging.value = false;
    suppressClick = true;
    const element = scroller.value;
    if (element?.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId);
  }

  function moveDrag(event: PointerEvent) {
    const element = scroller.value;
    if (!element || start?.pointer !== event.pointerId) return;
    if (!(event.buttons & 1)) {
      endDrag(event);
      return;
    }
    const distance = event[coordinate] - start.coordinate;
    if (!dragging.value) {
      if (Math.abs(distance) < 5) return;
      element.setPointerCapture(event.pointerId);
      dragging.value = true;
    }
    event.preventDefault();
    element[position] = start.scroll - distance;
  }

  function stopDragClick(event: MouseEvent) {
    if (!suppressClick || event.detail === 0) return;
    suppressClick = false;
    event.preventDefault();
    event.stopPropagation();
  }

  const dragEvents = {
    pointerdown: startDrag,
    pointermove: moveDrag,
    pointerup: endDrag,
    pointercancel: endDrag,
    lostpointercapture: endDrag,
    pointerleave(event: PointerEvent) { if (!dragging.value) endDrag(event); },
  };
  return { dragging, dragEvents, stopDragClick };
}
