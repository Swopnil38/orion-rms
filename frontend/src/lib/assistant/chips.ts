/** Which lookups to show under which answer. */
interface Stamped {
  id: string;
  created_at: string;
}
interface CallLike extends Stamped {
  message_id: string;
}

/**
 * The assistant's turns that only call tools have no text and are not shown, so their lookups are
 * attached to the next shown answer (the one the lookups led to). Lookups after the last answer
 * are returned as ``trailing``.
 */
export function chipsByMessage<C extends CallLike>(
  answers: readonly Stamped[],
  calls: readonly C[],
): { byMessage: Map<string, C[]>; trailing: C[] } {
  const byMessage = new Map<string, C[]>();
  const trailing: C[] = [];
  const ordered = [...answers].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
  for (const call of calls) {
    const own = ordered.find((m) => m.id === call.message_id);
    const owner = own ?? ordered.find((m) => Date.parse(m.created_at) >= Date.parse(call.created_at));
    if (!owner) {
      trailing.push(call);
      continue;
    }
    byMessage.set(owner.id, [...(byMessage.get(owner.id) ?? []), call]);
  }
  return { byMessage, trailing };
}
