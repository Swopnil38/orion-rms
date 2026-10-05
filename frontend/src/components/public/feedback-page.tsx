"use client";

import { CheckCircleIcon, StarIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { cn } from "@/lib/cn";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { TextareaField } from "@/components/ui/textarea-field";
import { ApiError } from "@/lib/api/client";
import { usePublicSurvey, useSubmitSurvey, type SurveyInfo } from "@/lib/api/public";

import { PublicPage, PublicQuery } from "./public-page";

export const RATINGS = [1, 2, 3, 4, 5] as const;
const MAX_COMMENT = 1000;

/** Post-visit survey (GST-05): one tap to rate, then an optional comment. The link is the credential. */
export function FeedbackPage({ token }: { token: string }) {
  const query = usePublicSurvey(token);
  return (
    <PublicPage>
      <PublicQuery query={query}>{(info) => <Survey token={token} info={info} />}</PublicQuery>
    </PublicPage>
  );
}

function Survey({ token, info }: { token: string; info: SurveyInfo }) {
  const t = useTranslations("guestFeedback");
  const tc = useTranslations("common");
  const submit = useSubmitSurvey(token);
  const [comment, setComment] = useState("");
  const [commentSent, setCommentSent] = useState(false);
  const rating = info.rating;

  const rate = (value: number) => submit.mutate({ rating: value });
  const sendComment = (event: FormEvent) => {
    event.preventDefault();
    if (!rating || !comment.trim()) return;
    submit.mutate({ rating, comment: comment.trim() }, { onSuccess: () => setCommentSent(true) });
  };

  const error = submit.error;
  return (
    <>
      <div className="flex flex-col gap-1">
        <h1 className="text-h1 font-bold tracking-tight">
          {info.answered ? t("thanksTitle") : t("title", { place: info.place })}
        </h1>
        {!info.answered ? <p className="text-body text-muted">{t("subtitle")}</p> : null}
      </div>

      <Card className="flex flex-col gap-4">
        <div role="radiogroup" aria-label={t("ratingLabel")} className="grid grid-cols-5 gap-2">
          {RATINGS.map((value) => {
            const on = rating !== null && value <= rating;
            return (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={rating === value}
                aria-label={t("rate", { count: value, label: t(`labels.${value}`) })}
                disabled={submit.isPending}
                onClick={() => rate(value)}
                className={cn(
                  "flex h-16 items-center justify-center rounded-md border transition-colors disabled:opacity-50",
                  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
                  on ? "border-warning bg-warning-bg text-warning" : "border-border-strong bg-surface text-subtle",
                )}
              >
                <StarIcon aria-hidden weight={on ? "fill" : "regular"} className="size-8 shrink-0" />
                <span className="sr-only">{value}</span>
              </button>
            );
          })}
        </div>
        <div className="flex justify-between text-caption text-muted" aria-hidden>
          <span>{t("labels.1")}</span>
          <span>{t("labels.5")}</span>
        </div>
        {submit.isPending ? (
          <p className="sr-only" role="status">
            {tc("loading")}
          </p>
        ) : null}
      </Card>

      {error ? (
        <p role="alert" className="rounded-md bg-danger-bg p-3 text-label text-danger">
          {error instanceof ApiError ? error.message : tc("errorGeneric")}
        </p>
      ) : null}

      {info.answered ? (
        commentSent ? (
          <p role="status" className="flex items-center gap-2 rounded-md bg-success-bg p-3 text-body text-success">
            <CheckCircleIcon aria-hidden weight="fill" className="size-5 shrink-0" />
            {t("commentThanks")}
          </p>
        ) : (
          <form onSubmit={sendComment} className="flex flex-col gap-3">
            <p role="status" className="text-body text-muted">
              {t("ratingSaved")}
            </p>
            <TextareaField
              label={t("commentLabel")}
              helper={t("commentHelper", { max: MAX_COMMENT })}
              rows={4}
              maxLength={MAX_COMMENT}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
            <Button
              type="submit"
              variant="primary"
              size="lg"
              fullWidth
              loading={submit.isPending}
              disabled={!comment.trim()}
            >
              {t("sendComment")}
            </Button>
          </form>
        )
      ) : null}
    </>
  );
}
