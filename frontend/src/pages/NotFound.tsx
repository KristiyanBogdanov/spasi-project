import { Anchor, Stack, Text } from "@mantine/core";
import { Link } from "react-router-dom";
import { PageHeader } from "../components/common/Common";
import { t } from "../i18n/bg";

export function NotFoundPage() {
  return (
    <Stack data-testid="page-not-found">
      <PageHeader title={t.app.notFoundTitle} />
      <Text>{t.app.notFoundText}</Text>
      <Anchor component={Link} to="/">
        {t.app.toHome}
      </Anchor>
    </Stack>
  );
}
