from types import SimpleNamespace
from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils.translation import override

from mainapp.admin import MAX_ARTICLE_IMAGE_SIZE, validate_article_image_size
from mainapp.models import (Article, ArticleCategory, Device, DeviceCategory,
                            DeviceType, Platform, RatingStar, RequiredDevice,
                            Scenario, ScenarioVariant, article_img_path)
from mainapp.templatetags.my_tags import render_article_text


class ArticleListPageTests(TestCase):
    def test_article_list_renders_featured_article_without_image(self):
        category = ArticleCategory.objects.create(title="Guides")
        article = Article.objects.create(
            title="A practical smart home guide",
            category=category,
            preambule="A short introduction to the guide.",
            text="Article body.",
        )

        response = self.client.get(reverse("mainapp:articles"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "article-featured-card")
        self.assertContains(response, article.title)
        self.assertContains(response, "article-image-placeholder")
        self.assertContains(
            response,
            reverse("mainapp:article_detail", kwargs={"slug": article.slug}),
        )

        category_response = self.client.get(
            reverse(
                "mainapp:articles_category",
                kwargs={"cat_slug": category.slug},
            )
        )

        self.assertEqual(category_response.status_code, 200)
        self.assertContains(category_response, "article-featured-card")


class ArticleDetailPageTests(TestCase):
    def test_article_detail_uses_focused_layout_without_sidebar_or_fake_actions(self):
        category = ArticleCategory.objects.create(title="Guides")
        article = Article.objects.create(
            title="A practical smart home guide",
            category=category,
            preambule="A concise article introduction.",
            text="<p>Article body.</p>",
        )

        response = self.client.get(
            reverse("mainapp:article_detail", kwargs={"slug": article.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "article-detail-page")
        self.assertContains(response, "article-detail-content")
        self.assertContains(response, article.title)
        self.assertContains(response, "Article body.")
        self.assertNotContains(response, "blog_right_sidebar")
        self.assertNotContains(response, "Lily and 4")
        self.assertNotContains(response, "facebook-f")


class ScenarioListPageTests(TestCase):
    def test_scenario_list_renders_cards_without_blog_sidebar(self):
        Platform.objects.create(title="SmartThings")
        scenario = Scenario.objects.create(
            title="Turn on the lights at sunset",
            description="A practical lighting automation.",
        )

        response = self.client.get(reverse("mainapp:scenarios"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "scenario-listing-page")
        self.assertContains(response, "scenario-card-grid")
        self.assertContains(response, "scenario-list-image-placeholder")
        self.assertContains(response, scenario.title)
        self.assertContains(response, "A practical lighting automation.")
        self.assertContains(response, scenario.get_absolute_url())
        self.assertNotContains(response, "scenario-platform-filters")
        self.assertNotContains(response, "blog_right_sidebar")

    def test_scenario_list_shows_empty_state(self):
        response = self.client.get(reverse("mainapp:scenarios"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "scenario-list-empty-state")

    def test_scenario_platform_filter_uses_scenario_variants(self):
        platform = Platform.objects.create(title="Aqara Home")
        other_platform = Platform.objects.create(title="SmartThings")
        matching_scenario = Scenario.objects.create(title="Aqara automation")
        other_scenario = Scenario.objects.create(title="SmartThings automation")
        ScenarioVariant.objects.create(
            scenario=matching_scenario,
            platform=platform,
        )
        ScenarioVariant.objects.create(
            scenario=other_scenario,
            platform=other_platform,
        )

        response = self.client.get(
            reverse(
                "mainapp:scenarios_category",
                kwargs={"platform_id": platform.id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, matching_scenario.title)
        self.assertNotContains(response, other_scenario.title)


class ScenarioDetailContentTests(TestCase):
    def test_scenario_page_renders_idea_short_description_and_implementation(self):
        scenario = Scenario.objects.create(
            title="A practical smart home scenario",
            idea="<p>Why this automation is useful.</p><script>alert('unsafe')</script>",
            description="<p>Catalog-only summary.</p>",
            text="<p>How to configure the automation.</p>",
        )
        platform = Platform.objects.create(title="Aqara Home")
        device_category = DeviceCategory.objects.create(title="Sensors")
        device_type = DeviceType.objects.create(
            category=device_category,
            title="Leak sensor",
        )
        scenario.device_types.add(device_type)
        RatingStar.objects.bulk_create(
            [RatingStar(value=value) for value in range(1, 6)]
        )
        ScenarioVariant.objects.create(
            scenario=scenario,
            platform=platform,
            title="Variant title should stay hidden",
            description="Variant description should stay hidden",
        )

        with override("ru"):
            response = self.client.get(
                reverse("mainapp:scenario_detail", kwargs={"slug": scenario.slug})
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Идея")
        self.assertContains(response, "Реализация")
        self.assertContains(response, "Типы используемых устройств")
        self.assertContains(response, "Why this automation is useful.")
        self.assertContains(response, "How to configure the automation.")
        self.assertContains(response, platform.title)
        self.assertContains(response, device_type.title)
        self.assertContains(response, "scenario-rating-stars")
        self.assertEqual(response.content.count(b'class="scenario-rating-input"'), 5)
        self.assertNotContains(response, "Catalog-only summary.")
        self.assertNotContains(response, "Variant title should stay hidden")
        self.assertNotContains(response, "Variant description should stay hidden")
        self.assertNotContains(response, "<script>alert('unsafe')</script>")
        self.assertNotContains(response, "Attention! Depending on the version")
        self.assertNotContains(response, "blog_right_sidebar")
        self.assertNotContains(response, "facebook-f")

    def test_authenticated_user_sees_personalized_ecosystem_devices(self):
        ecosystem = Platform.objects.create(title="Aqara Home")
        category = DeviceCategory.objects.create(title="Smart devices")
        lamp_type = DeviceType.objects.create(category=category, title="Lamp")
        sensor_type = DeviceType.objects.create(category=category, title="Leak sensor")

        owned_lamp = Device.objects.create(
            category=category,
            device_type=lamp_type,
            title="My Aqara lamp",
            model_name="Lamp 1",
            size="Small",
            power="USB",
            temperature="-10..40",
            package_contents="1 lamp",
        )
        fallback_sensor = Device.objects.create(
            category=category,
            device_type=sensor_type,
            title="Aqara leak sensor",
            model_name="Sensor 1",
            size="Small",
            power="Battery",
            temperature="-10..40",
            package_contents="1 sensor",
        )
        owned_lamp.ecosystem.add(ecosystem)
        fallback_sensor.ecosystem.add(ecosystem)

        scenario = Scenario.objects.create(title="Protect the kitchen")
        variant = ScenarioVariant.objects.create(scenario=scenario, platform=ecosystem)
        RequiredDevice.objects.create(variant=variant, device=owned_lamp, quantity=1)
        RequiredDevice.objects.create(variant=variant, device=fallback_sensor, quantity=2)

        user = get_user_model().objects.create_user(
            username="scenario-user",
            first_name="Test",
            date_of_birth=None,
            email="scenario@example.com",
            password="test-password",
        )
        user.ecosystem = ecosystem
        user.is_active = True
        user.save(update_fields=["ecosystem", "is_active"])
        user.devices.add(owned_lamp)
        self.client.force_login(user)

        response = self.client.get(scenario.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["personalized_variant"].pk, variant.pk)
        self.assertContains(response, "Вариант для вашей экосистемы")
        self.assertContains(response, "My Aqara lamp")
        self.assertContains(response, "Aqara leak sensor")
        self.assertContains(response, "У вас есть")
        self.assertContains(response, "Купить")
        self.assertEqual(response.context["personalized_variant"].pk, variant.pk)

    def test_owned_device_priority_matches_selected_ecosystem(self):
        aqara = Platform.objects.create(title="Aqara Home")
        yandex = Platform.objects.create(title="Yandex Alice")
        category = DeviceCategory.objects.create(title="Hubs")
        gateway_type = DeviceType.objects.create(category=category, title="Zigbee gateway")

        aqara_hub = Device.objects.create(
            category=category,
            device_type=gateway_type,
            title="Aqara Hub M1S",
            model_name="M1S",
            size="Small",
            power="USB",
            temperature="-10..40",
            package_contents="1 hub",
        )
        yandex_hub = Device.objects.create(
            category=category,
            device_type=gateway_type,
            title="Yandex Station Mini Pro",
            model_name="Mini Pro",
            size="Small",
            power="USB",
            temperature="-10..40",
            package_contents="1 hub",
        )
        aqara_hub.ecosystem.add(aqara)
        yandex_hub.ecosystem.add(yandex)

        scenario = Scenario.objects.create(title="Prioritize compatible gateway")
        scenario.device_types.add(gateway_type)
        aqara_variant = ScenarioVariant.objects.create(scenario=scenario, platform=aqara)
        RequiredDevice.objects.create(variant=aqara_variant, device=aqara_hub)

        user = get_user_model().objects.create_user(
            username="gateway-user",
            first_name="Gateway",
            date_of_birth=None,
            email="gateway@example.com",
            password="test-password",
        )
        user.ecosystem = aqara
        user.is_active = True
        user.save(update_fields=["ecosystem", "is_active"])
        user.devices.add(yandex_hub, aqara_hub)
        self.client.force_login(user)

        response = self.client.get(scenario.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        item = response.context["personalized_items"][0]
        self.assertEqual(item["owned_device"].pk, aqara_hub.pk)
        self.assertIsNone(item["fallback_device"])

    def test_exact_required_owned_device_wins_with_stale_ecosystem_link(self):
        aqara = Platform.objects.create(title="Aqara Home")
        category = DeviceCategory.objects.create(title="Hubs")
        gateway_type = DeviceType.objects.create(category=category, title="Zigbee gateway")

        aqara_hub = Device.objects.create(
            category=category,
            device_type=gateway_type,
            title="Aqara Hub M1S",
            model_name="M1S",
            size="Small",
            power="USB",
            temperature="-10..40",
            package_contents="1 hub",
        )

        scenario = Scenario.objects.create(title="Exact owned hub")
        aqara_variant = ScenarioVariant.objects.create(scenario=scenario, platform=aqara)
        RequiredDevice.objects.create(variant=aqara_variant, device=aqara_hub)

        user = get_user_model().objects.create_user(
            username="exact-hub-user",
            first_name="Exact",
            date_of_birth=None,
            email="exact-hub@example.com",
            password="test-password",
        )
        user.ecosystem = aqara
        user.is_active = True
        user.save(update_fields=["ecosystem", "is_active"])
        user.devices.add(aqara_hub)
        self.client.force_login(user)

        response = self.client.get(scenario.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        item = response.context["personalized_items"][0]
        self.assertEqual(item["owned_device"].pk, aqara_hub.pk)
        self.assertIsNone(item["fallback_device"])

    def test_personalized_section_does_not_leak_device_from_other_ecosystem(self):
        aqara = Platform.objects.create(title="Aqara Home")
        yandex = Platform.objects.create(title="Yandex Alice")
        category = DeviceCategory.objects.create(title="Hubs")
        gateway_type = DeviceType.objects.create(category=category, title="Zigbee gateway")

        aqara_hub = Device.objects.create(
            category=category,
            device_type=gateway_type,
            title="Aqara Hub M1S",
            model_name="M1S",
            size="Small",
            power="USB",
            temperature="-10..40",
            package_contents="1 hub",
        )
        yandex_hub = Device.objects.create(
            category=category,
            device_type=gateway_type,
            title="Yandex Station Mini Pro",
            model_name="Mini Pro",
            size="Small",
            power="USB",
            temperature="-10..40",
            package_contents="1 hub",
        )
        yandex_hub.ecosystem.add(yandex)

        scenario = Scenario.objects.create(title="Control devices")
        scenario.device_types.add(gateway_type)
        yandex_variant = ScenarioVariant.objects.create(scenario=scenario, platform=yandex)
        RequiredDevice.objects.create(variant=yandex_variant, device=yandex_hub)

        aqara_variant = ScenarioVariant.objects.create(scenario=scenario, platform=aqara)
        RequiredDevice.objects.create(variant=aqara_variant, device=yandex_hub)

        user = get_user_model().objects.create_user(
            username="aqara-user",
            first_name="Aqara",
            date_of_birth=None,
            email="aqara@example.com",
            password="test-password",
        )
        user.ecosystem = aqara
        user.is_active = True
        user.save(update_fields=["ecosystem", "is_active"])
        self.client.force_login(user)

        response = self.client.get(scenario.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Zigbee gateway")
        self.assertContains(response, "Нет в вашей экосистеме")
        item = response.context["personalized_items"][0]
        self.assertIsNone(item["owned_device"])
        self.assertIsNone(item["fallback_device"])
        self.assertEqual(item["device_type"].title, "Zigbee gateway")

    def test_personalized_section_appears_without_exact_scenario_variant(self):
        selected_ecosystem = Platform.objects.create(title="Yandex Alice")
        unavailable_ecosystem = Platform.objects.create(title="Aqara Home")
        category = DeviceCategory.objects.create(title="Smart devices")
        lamp_type = DeviceType.objects.create(category=category, title="Lamp")

        ecosystem_device = Device.objects.create(
            category=category,
            device_type=lamp_type,
            title="Yandex lamp",
            model_name="Lamp Y1",
            size="Small",
            power="USB",
            temperature="-10..40",
            package_contents="1 lamp",
        )
        ecosystem_device.ecosystem.add(selected_ecosystem)

        scenario = Scenario.objects.create(title="Turn on the lights")
        scenario.device_types.add(lamp_type)
        unavailable_variant = ScenarioVariant.objects.create(
            scenario=scenario,
            platform=unavailable_ecosystem,
        )
        RequiredDevice.objects.create(variant=unavailable_variant, device=ecosystem_device)

        user = get_user_model().objects.create_user(
            username="yandex-user",
            first_name="Yandex",
            date_of_birth=None,
            email="yandex@example.com",
            password="test-password",
        )
        user.ecosystem = selected_ecosystem
        user.is_active = True
        user.save(update_fields=["ecosystem", "is_active"])
        self.client.force_login(user)

        response = self.client.get(scenario.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Вариант для вашей экосистемы")
        self.assertContains(response, "Yandex lamp")
        self.assertContains(response, "Yandex Alice")
        self.assertIsNone(response.context["personalized_variant"])


class ScenarioIdeaMigrationTests(TransactionTestCase):
    migrate_from = [("mainapp", "0038_update_platform_descriptions")]
    migrate_to = [("mainapp", "0039_scenario_idea_text")]

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_from)
        old_apps = executor.loader.project_state(self.migrate_from).apps
        Idea = old_apps.get_model("mainapp", "Idea")
        Scenario = old_apps.get_model("mainapp", "Scenario")

        populated_idea = Idea.objects.create(
            title="A useful idea",
            description="<p>Copied idea text.</p>",
        )
        empty_idea = Idea.objects.create(title="Idea title fallback", description="")
        self.populated_scenario_id = Scenario.objects.create(
            title="Scenario with idea description",
            slug="scenario-with-idea-description",
            idea=populated_idea,
        ).pk
        self.fallback_scenario_id = Scenario.objects.create(
            title="Scenario with idea title",
            slug="scenario-with-idea-title",
            idea=empty_idea,
        ).pk

        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        self.new_apps = executor.loader.project_state(self.migrate_to).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_migration_copies_idea_description_and_falls_back_to_title(self):
        Scenario = self.new_apps.get_model("mainapp", "Scenario")

        self.assertEqual(
            Scenario.objects.get(pk=self.populated_scenario_id).idea,
            "<p>Copied idea text.</p>",
        )
        self.assertEqual(
            Scenario.objects.get(pk=self.fallback_scenario_id).idea,
            "Idea title fallback",
        )


class SearchFunctionalityTests(TestCase):
    def setUp(self):
        category = ArticleCategory.objects.create(title="Guides")
        self.article = Article.objects.create(
            title="Яркая статья",
            category=category,
            text="Текст статьи.",
        )
        self.scenario = Scenario.objects.create(
            title="Яркий сценарий",
            text="Текст сценария.",
        )

    def test_search_is_case_insensitive_for_cyrillic(self):
        self.assertTrue(
            Article.objects.search("ЯРКАЯ")
            .filter(pk=self.article.pk)
            .exists()
        )
        self.assertTrue(
            Article.objects.search("ТЕКСТ СТАТЬИ")
            .filter(pk=self.article.pk)
            .exists()
        )
        self.assertTrue(
            Scenario.objects.search("ЯРКИЙ").filter(pk=self.scenario.pk).exists()
        )

    def test_short_search_returns_results_without_error(self):
        for query in ("я", "яр"):
            with self.subTest(query=query):
                response = self.client.get(
                    reverse("mainapp:search"),
                    {"q": query},
                )

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, self.article.title)
                self.assertContains(response, self.scenario.title)
                self.assertContains(
                    response,
                    self.scenario.get_absolute_url(),
                )

    def test_search_treats_regex_metacharacters_as_plain_text(self):
        self.article.title = "Температура + датчик"
        self.article.save(update_fields=["title"])

        self.assertTrue(
            Article.objects.search("+").filter(pk=self.article.pk).exists()
        )

    def test_search_results_use_styled_cards_and_escape_article_html(self):
        self.article.text = '<p>Содержимое</p><script>alert("unsafe")</script>'
        self.article.save(update_fields=["text"])

        response = self.client.get(
            reverse("mainapp:search"),
            {"q": "ЯРКАЯ"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "search-result-card")
        self.assertContains(response, "search-results-count")
        self.assertContains(response, "Содержимое")
        self.assertNotContains(
            response,
            '<script>alert("unsafe")</script>',
        )

    def test_search_page_shows_empty_states_for_empty_and_unmatched_queries(self):
        empty_response = self.client.get(reverse("mainapp:search"))
        no_results_response = self.client.get(
            reverse("mainapp:search"),
            {"q": "несуществующий запрос"},
        )

        self.assertEqual(empty_response.status_code, 200)
        self.assertContains(empty_response, "search-empty-state--welcome")
        self.assertEqual(no_results_response.status_code, 200)
        self.assertContains(no_results_response, "search-empty-state")


class TagResultsPageTests(TestCase):
    def setUp(self):
        category = ArticleCategory.objects.create(title="Guides")
        self.article = Article.objects.create(
            title="Tagged article",
            category=category,
            preambule="Article summary",
            text="Article body",
        )
        self.scenario = Scenario.objects.create(
            title="Tagged scenario",
            description="Scenario summary",
            text="Scenario body",
        )
        self.article.tags.add("smart-home")
        self.scenario.tags.add("smart-home")

    def test_tag_page_renders_tagged_articles_and_scenarios_as_cards(self):
        with override("ru"):
            response = self.client.get(
                reverse(
                    "mainapp:list_by_tag",
                    kwargs={"tag_slug": "smart-home"},
                )
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Поиск по тегу")
        self.assertContains(response, "tag-results-heading")
        self.assertContains(response, "search-result-card")
        self.assertContains(response, self.article.title)
        self.assertContains(response, self.scenario.title)
        self.assertContains(
            response,
            reverse("mainapp:article_detail", kwargs={"slug": self.article.slug}),
        )
        self.assertContains(response, self.scenario.get_absolute_url())

    def test_tag_page_handles_invalid_page_numbers(self):
        response = self.client.get(
            reverse("mainapp:list_by_tag", kwargs={"tag_slug": "smart-home"}),
            {"page": "invalid"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.article.title)


class ArticleImageRenderingTests(SimpleTestCase):
    def test_renders_safe_formatting_and_uploaded_image_token(self):
        image = SimpleNamespace(
            pk=7,
            image=SimpleNamespace(url="/media/articles_img/article/photo.png"),
            alt='<unsafe "caption">',
        )
        article = SimpleNamespace(
            images=SimpleNamespace(
                filter=Mock(return_value=[image]),
            )
        )

        rendered = render_article_text(
            '<p><strong>Important</strong></p><script>alert("xss")</script>'
            '\n[[article-image:7]]',
            article,
        )

        self.assertIn("<p><strong>Important</strong></p>", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn('alert("xss")', rendered)
        self.assertIn(
            '<img src="/media/articles_img/article/photo.png" '
            'alt="&lt;unsafe &quot;caption&quot;&gt;" '
            'class="img-fluid article-inline-image" '
            'style="max-height:600px;width:auto;max-width:100%;object-fit:contain;">',
            rendered,
        )
        self.assertIn("<br>", rendered)

    def test_removes_unsafe_attributes_and_javascript_links(self):
        article = SimpleNamespace(
            images=SimpleNamespace(filter=Mock(return_value=[])),
        )

        rendered = render_article_text(
            '<p onclick="alert(1)">Text</p>'
            '<a href="javascript:alert(1)">link</a>',
            article,
        )

        self.assertEqual(rendered, "<p>Text</p><a>link</a>")

    def test_preserves_article_images_tables_and_youtube_embeds(self):
        article = SimpleNamespace(
            images=SimpleNamespace(filter=Mock(return_value=[])),
        )

        rendered = render_article_text(
            '<table border="1"><tr><td>Cell</td></tr></table>'
            '<img src="/media/photo.jpg" alt="Photo" width="640">'
            '<iframe src="https://www.youtube.com/embed/video-id" '
            'width="640" height="360"></iframe>',
            article,
        )

        self.assertIn('<table border="1">', rendered)
        self.assertIn('<img src="/media/photo.jpg" alt="Photo" width="640">', rendered)
        self.assertIn(
            '<iframe src="https://www.youtube.com/embed/video-id" '
            'width="640" height="360"></iframe>',
            rendered,
        )

    def test_converts_local_development_media_urls_to_relative_urls(self):
        article = SimpleNamespace(
            images=SimpleNamespace(filter=Mock(return_value=[])),
        )

        rendered = render_article_text(
            '<img src="http://0.0.0.0:8000/media/articles_img/photo.jpg" alt="Photo">'
            "<img src='https://localhost:8000/media/articles_img/other.jpg'>",
            article,
        )

        self.assertIn(
            '<img src="/media/articles_img/photo.jpg" alt="Photo">',
            rendered,
        )
        self.assertIn(
            '<img src="/media/articles_img/other.jpg">',
            rendered,
        )
        self.assertNotIn("0.0.0.0", rendered)
        self.assertNotIn("localhost:8000", rendered)

    def test_removes_untrusted_iframe_sources(self):
        article = SimpleNamespace(
            images=SimpleNamespace(filter=Mock(return_value=[])),
        )

        rendered = render_article_text(
            '<iframe src="https://attacker.example/embed/content"></iframe>',
            article,
        )

        self.assertNotIn("attacker.example", rendered)
        self.assertNotIn('src="', rendered)

    def test_unknown_image_token_is_rendered_as_text(self):
        article = SimpleNamespace(
            images=SimpleNamespace(filter=Mock(return_value=[])),
        )

        rendered = render_article_text("[[article-image:9]]", article)

        self.assertEqual(rendered, "[[article-image:9]]")

    def test_article_image_upload_uses_related_article_slug(self):
        image = SimpleNamespace(article=SimpleNamespace(slug="an-article"))

        self.assertEqual(
            article_img_path(image, "photo.png"),
            "articles_img/an-article/photo.png",
        )

    def test_article_image_upload_rejects_files_over_10_mib(self):
        image = SimpleNamespace(size=MAX_ARTICLE_IMAGE_SIZE + 1)

        with self.assertRaises(ValidationError):
            validate_article_image_size(image)

    def test_article_image_upload_accepts_files_at_10_mib(self):
        image = SimpleNamespace(size=MAX_ARTICLE_IMAGE_SIZE)

        validate_article_image_size(image)
