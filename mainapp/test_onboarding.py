from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mainapp.models import (Device, DeviceCategory, DeviceType, Platform,
                            Protocol, PurchaseLink)


class OnboardingFlowTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="onboarding-user",
            first_name="Test",
            date_of_birth="1990-01-01",
            email="onboarding@example.test",
            password="Test-password-123",
        )
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.client.force_login(self.user)

        self.platform_a = Platform.objects.create(
            title="Platform A",
            description="First ecosystem",
        )
        self.platform_b = Platform.objects.create(
            title="Platform B",
            description="Second ecosystem",
        )
        self.category = DeviceCategory.objects.create(title="Sensors")

    def test_homepage_guest_button_opens_registration(self):
        self.client.logout()

        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(reverse("mainapp:main_page"))

        self.assertContains(response, "Registration")
        self.assertContains(response, reverse("authapp:register"))
        self.assertNotContains(response, "Onboarding personalisation")

    def test_homepage_incomplete_user_button_opens_onboarding(self):
        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(reverse("mainapp:main_page"))

        self.assertContains(response, "Onboarding personalisation")
        self.assertContains(response, reverse("mainapp:onboarding_start"))
        self.assertNotContains(response, "Go to personal account")

    def test_homepage_completed_user_button_opens_personal_account(self):
        self.user.onboarding_completed = True
        self.user.save(update_fields=["onboarding_completed"])

        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(reverse("mainapp:main_page"))

        self.assertContains(response, "Personal account")
        self.assertContains(
            response,
            reverse(
                "mainapp:personal_page",
                kwargs={"username": self.user.username},
            ),
        )
        self.assertNotContains(response, "Onboarding personalisation")

    def test_personal_account_offers_onboarding_only_until_completed(self):
        account_url = reverse(
            "mainapp:personal_page",
            kwargs={"username": self.user.username},
        )
        with self.settings(LANGUAGE_CODE="en"):
            incomplete_response = self.client.get(account_url)

        self.assertContains(incomplete_response, "Onboarding personalisation")
        self.user.onboarding_completed = True
        self.user.save(update_fields=["onboarding_completed"])

        with self.settings(LANGUAGE_CODE="en"):
            completed_response = self.client.get(account_url)

        self.assertNotContains(completed_response, "Onboarding personalisation")

    def create_device(self, title, platforms):
        device_type = DeviceType.objects.create(
            title=f"{title} type",
            category=self.category,
        )
        device = Device.objects.create(
            category=self.category,
            device_type=device_type,
            title=title,
            model_name=f"{title} model",
            size="Small",
            power="Battery",
            temperature="0-40 C",
            package_contents="1 device",
        )
        device.ecosystem.set(platforms)
        return device

    def test_device_catalog_uses_cards_and_keeps_add_remove_actions(self):
        device = self.create_device("Catalog sensor", [self.platform_a])
        catalog_url = reverse("mainapp:devices-list")

        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(catalog_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "device-listing-layout")
        self.assertContains(response, "device-filter-panel")
        self.assertContains(response, "device-card-grid")
        self.assertContains(response, device.title)
        self.assertContains(
            response,
            reverse("mainapp:add_device", kwargs={"slug": device.slug}),
        )
        self.assertNotContains(response, "single_jobs")

        self.user.devices.add(device)
        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(catalog_url)

        self.assertContains(
            response,
            reverse("mainapp:delete_device", kwargs={"slug": device.slug}),
        )

    def test_device_detail_uses_editorial_layout_and_shows_device_information(self):
        device = self.create_device("Detail sensor", [self.platform_a])
        protocol = Protocol.objects.create(title="Zigbee")
        device.protocols.add(protocol)
        purchase_link = PurchaseLink.objects.create(
            device=device,
            marketplace=PurchaseLink.MARKETPLACE_OZON,
            url="https://example.test/device",
        )

        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(
                reverse("mainapp:devices_detail", kwargs={"slug": device.slug})
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "device-detail-page")
        self.assertContains(response, "device-detail-specs")
        self.assertContains(response, "device-detail-purchase")
        self.assertContains(response, device.title)
        self.assertContains(response, device.category.title)
        self.assertContains(response, self.platform_a.title)
        self.assertContains(response, protocol.title)
        self.assertContains(response, device.temperature)
        self.assertContains(response, purchase_link.url)
        self.assertContains(response, "device-detail-list-action")
        self.assertContains(
            response,
            f'href="{reverse("mainapp:devices-list")}?category={device.category.pk}"',
        )
        self.assertContains(
            response,
            f'href="{reverse("mainapp:devices-list")}?category={device.category.pk}&device_type={device.device_type.pk}"',
        )
        self.assertContains(response, "device-detail-list-panel")
        self.assertContains(response, "device-detail-purchase-links")
        self.assertNotContains(response, "job_details_area")
        self.assertNotContains(response, "facebook")

        self.user.devices.add(device)
        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(
                reverse("mainapp:devices_detail", kwargs={"slug": device.slug})
            )

        self.assertContains(
            response,
            reverse("mainapp:delete_device", kwargs={"slug": device.slug}),
        )

    def test_answer_no_routes_directly_to_all_ecosystems(self):
        response = self.client.post(
            reverse("mainapp:onboarding_start"),
            {"has_devices": "no"},
        )

        self.assertRedirects(
            response,
            reverse("mainapp:onboarding_ecosystems"),
        )
        ecosystem_response = self.client.get(
            reverse("mainapp:onboarding_ecosystems")
        )
        self.assertContains(ecosystem_response, "Platform A")
        self.assertContains(ecosystem_response, "Platform B")
        self.assertContains(ecosystem_response, "First ecosystem")

    def test_onboarding_hides_hub_variants_and_maps_device_compatibility(self):
        base_ecosystem = Platform.objects.create(
            title="Apple Home (HomeKit)",
            description="Умный дом от Apple",
        )
        hub_ecosystem = Platform.objects.create(
            title="Apple Home (with Hub)",
            description="Requires a hub",
        )

        response = self.client.post(
            reverse("mainapp:onboarding_start"),
            {"has_devices": "no"},
            follow=True,
        )
        self.assertContains(response, "Apple Home (HomeKit)")
        self.assertNotContains(response, "Apple Home (with Hub)")

        device = self.create_device("Hub-connected sensor", [hub_ecosystem])
        self.client.post(
            reverse("mainapp:onboarding_start"),
            {"has_devices": "yes"},
        )
        selection_response = self.client.post(
            reverse("mainapp:onboarding_devices"),
            {"devices": [str(device.pk)]},
        )
        self.assertRedirects(
            selection_response,
            reverse("mainapp:onboarding_ecosystems"),
        )
        compatible_response = self.client.get(
            reverse("mainapp:onboarding_ecosystems")
        )
        self.assertContains(compatible_response, "Apple Home (HomeKit)")
        self.assertNotContains(compatible_response, "Apple Home (with Hub)")

        completion_response = self.client.post(
            reverse("mainapp:onboarding_ecosystems"),
            {"ecosystem": str(base_ecosystem.pk)},
        )
        self.assertRedirects(
            completion_response,
            reverse(
                "mainapp:personal_page",
                kwargs={"username": self.user.username},
            ),
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.ecosystem, base_ecosystem)

    def test_personal_account_shows_unselected_ecosystem_and_setup_link(self):
        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(
                reverse(
                    "mainapp:personal_page",
                    kwargs={"username": self.user.username},
                )
            )

        self.assertContains(response, "My ecosystem")
        self.assertContains(response, "Choose ecosystem")
        self.assertContains(
            response,
            reverse("mainapp:onboarding_start"),
        )
        self.assertContains(response, "img/default-avatar.svg")
        self.assertContains(response, "Account settings")
        self.assertContains(response, "Add devices")
        self.assertContains(response, reverse("mainapp:devices-list"))

    def test_personal_account_device_list_uses_homepage_cards(self):
        device = self.create_device("Account sensor", [self.platform_a])
        self.user.devices.add(device)

        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(
                reverse(
                    "mainapp:personal_page",
                    kwargs={"username": self.user.username},
                )
            )

        self.assertContains(response, "home-info-card home-device-card")
        self.assertContains(response, device.title)
        self.assertNotContains(
            response,
            'class="boxed-btn3">Add devices</a>',
        )

    def test_unsupported_ecosystem_badge_appears_in_catalog_and_account(self):
        unsupported_device = self.create_device(
            "Platform B sensor",
            [self.platform_b],
        )
        compatible_device = self.create_device(
            "Platform A sensor",
            [self.platform_a],
        )
        unknown_compatibility_device = self.create_device(
            "Unspecified sensor",
            [],
        )
        self.user.ecosystem = self.platform_a
        self.user.onboarding_completed = True
        self.user.save(update_fields=["ecosystem", "onboarding_completed"])
        self.user.devices.add(
            unsupported_device,
            compatible_device,
            unknown_compatibility_device,
        )

        with self.settings(LANGUAGE_CODE="en"):
            catalog_response = self.client.get(
                reverse("mainapp:devices-list")
            )
            homepage_response = self.client.get(
                reverse("mainapp:main_page")
            )
            account_response = self.client.get(
                reverse(
                    "mainapp:personal_page",
                    kwargs={"username": self.user.username},
                )
            )

        self.assertContains(
            catalog_response,
            "Does not work with Platform A",
            count=1,
        )
        self.assertContains(
            homepage_response,
            "Does not work with Platform A",
            count=1,
        )
        self.assertContains(
            account_response,
            "Does not work with Platform A",
            count=1,
        )
        self.assertContains(catalog_response, unsupported_device.title)

    def test_hub_variant_is_compatible_with_its_base_ecosystem(self):
        base_ecosystem = Platform.objects.create(
            title="Apple Home (HomeKit)",
            description="Apple smart home",
        )
        hub_variant = Platform.objects.create(
            title="Apple Home (with Hub)",
            description="Apple smart home with hub",
        )
        device = self.create_device("Hub sensor", [hub_variant])
        self.user.ecosystem = base_ecosystem
        self.user.save(update_fields=["ecosystem"])
        self.user.devices.add(device)

        with self.settings(LANGUAGE_CODE="en"):
            catalog_response = self.client.get(
                reverse("mainapp:devices-list")
            )

        self.assertContains(catalog_response, device.title)
        self.assertNotContains(
            catalog_response,
            "Does not work with Apple Home (HomeKit)",
        )

    def test_personal_account_shows_selected_ecosystem_and_change_link(self):
        self.user.ecosystem = self.platform_a
        self.user.save(update_fields=["ecosystem"])

        with self.settings(LANGUAGE_CODE="en"):
            response = self.client.get(
                reverse(
                    "mainapp:personal_page",
                    kwargs={"username": self.user.username},
                )
            )

        self.assertContains(response, "My ecosystem")
        self.assertContains(response, "Platform A")
        self.assertContains(response, "Change")
        self.assertContains(
            response,
            reverse("mainapp:onboarding_ecosystems"),
        )

    def test_ecosystem_selection_can_be_opened_directly_from_account(self):
        response = self.client.get(
            reverse("mainapp:onboarding_ecosystems")
        )
        self.assertContains(response, "Platform A")
        self.assertContains(response, "Platform B")

        completion_response = self.client.post(
            reverse("mainapp:onboarding_ecosystems"),
            {"ecosystem": str(self.platform_b.pk)},
        )
        self.assertRedirects(
            completion_response,
            reverse(
                "mainapp:personal_page",
                kwargs={"username": self.user.username},
            ),
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.ecosystem, self.platform_b)
        self.assertTrue(self.user.onboarding_completed)

    def test_onboarding_pages_require_authentication(self):
        self.client.logout()

        response = self.client.get(reverse("mainapp:onboarding_start"))

        self.assertRedirects(
            response,
            f"{reverse('account_login')}?next={reverse('mainapp:onboarding_start')}",
        )

    def test_answer_yes_routes_to_searchable_device_selection(self):
        self.create_device("Motion sensor", [self.platform_a])
        response = self.client.post(
            reverse("mainapp:onboarding_start"),
            {"has_devices": "yes"},
        )

        self.assertRedirects(
            response,
            reverse("mainapp:onboarding_devices"),
        )
        search_response = self.client.get(
            reverse("mainapp:onboarding_devices"),
            {"q": "Motion"},
        )
        self.assertContains(search_response, "Motion sensor")
        self.assertNotContains(search_response, "No devices match your search.")

    def test_device_selection_paginates_30_and_preserves_selection(self):
        devices = [
            self.create_device(
                f"Pagination sensor {index:02d}",
                [self.platform_a],
            )
            for index in range(31)
        ]
        self.client.post(
            reverse("mainapp:onboarding_start"),
            {"has_devices": "yes"},
        )
        devices_url = reverse("mainapp:onboarding_devices")

        first_page = self.client.get(devices_url)
        self.assertEqual(first_page.context["devices_page"].paginator.per_page, 30)
        self.assertEqual(len(first_page.context["devices_page"].object_list), 30)
        self.assertContains(first_page, "Pagination sensor 00")
        self.assertNotContains(first_page, "Pagination sensor 30")

        page_two_response = self.client.post(
            devices_url,
            {
                "action": "page",
                "page": "2",
                "devices": [str(devices[0].pk)],
            },
        )
        self.assertRedirects(page_two_response, f"{devices_url}?page=2")
        second_page = self.client.get(page_two_response.url)
        self.assertContains(second_page, "Pagination sensor 30")
        self.assertNotContains(second_page, "Pagination sensor 00")
        self.assertContains(
            second_page,
            f'<input type="hidden" name="devices" value="{devices[0].pk}">',
            html=True,
        )

        next_response = self.client.post(
            devices_url,
            {
                "action": "next",
                "page": "2",
                "devices": [str(devices[0].pk), str(devices[30].pk)],
            },
        )
        self.assertRedirects(
            next_response,
            reverse("mainapp:onboarding_ecosystems"),
        )
        self.assertSetEqual(
            set(self.client.session["onboarding_device_ids"]),
            {devices[0].pk, devices[30].pk},
        )

    def test_search_keeps_selected_devices_outside_current_results(self):
        first_device = self.create_device("Motion sensor", [self.platform_a])
        second_device = self.create_device("Door sensor", [self.platform_a])
        third_device = self.create_device("Smart switch", [self.platform_a])
        self.client.post(
            reverse("mainapp:onboarding_start"),
            {"has_devices": "yes"},
        )

        first_search = self.client.post(
            reverse("mainapp:onboarding_devices"),
            {
                "action": "search",
                "q": "Smart",
                "devices": [str(first_device.pk), str(second_device.pk)],
            },
        )
        self.assertRedirects(
            first_search,
            f"{reverse('mainapp:onboarding_devices')}?q=Smart",
        )
        first_search_results = self.client.get(first_search.url)
        self.assertContains(first_search_results, "Smart switch")
        self.assertContains(
            first_search_results,
            f'<input type="hidden" name="devices" value="{first_device.pk}">',
            html=True,
        )
        self.assertContains(
            first_search_results,
            f'<input type="hidden" name="devices" value="{second_device.pk}">',
            html=True,
        )

        second_search = self.client.post(
            reverse("mainapp:onboarding_devices"),
            {
                "action": "search",
                "q": "Motion",
                "devices": [
                    str(first_device.pk),
                    str(second_device.pk),
                    str(third_device.pk),
                ],
            },
        )
        self.assertRedirects(
            second_search,
            f"{reverse('mainapp:onboarding_devices')}?q=Motion",
        )
        second_search_results = self.client.get(second_search.url)
        self.assertContains(second_search_results, "Motion sensor")
        self.assertContains(
            second_search_results,
            f'<input type="hidden" name="devices" value="{second_device.pk}">',
            html=True,
        )
        self.assertContains(
            second_search_results,
            f'<input type="hidden" name="devices" value="{third_device.pk}">',
            html=True,
        )

        next_response = self.client.post(
            reverse("mainapp:onboarding_devices"),
            {
                "action": "next",
                "q": "Motion",
                "devices": [
                    str(first_device.pk),
                    str(second_device.pk),
                    str(third_device.pk),
                ],
            },
        )
        self.assertRedirects(
            next_response,
            reverse("mainapp:onboarding_ecosystems"),
        )
        self.assertSetEqual(
            set(self.client.session["onboarding_device_ids"]),
            {first_device.pk, second_device.pk, third_device.pk},
        )

    def test_selected_devices_limit_ecosystems_and_finish_onboarding(self):
        existing_device = self.create_device(
            "Existing sensor",
            [self.platform_a, self.platform_b],
        )
        selected_device = self.create_device(
            "Selected sensor",
            [self.platform_a],
        )
        self.user.devices.add(existing_device)

        self.client.post(
            reverse("mainapp:onboarding_start"),
            {"has_devices": "yes"},
        )
        selection_response = self.client.post(
            reverse("mainapp:onboarding_devices"),
            {"devices": [str(selected_device.pk)]},
        )
        self.assertRedirects(
            selection_response,
            reverse("mainapp:onboarding_ecosystems"),
        )

        ecosystem_response = self.client.get(
            reverse("mainapp:onboarding_ecosystems")
        )
        self.assertContains(ecosystem_response, "Platform A")
        self.assertNotContains(ecosystem_response, "Platform B")

        completion_response = self.client.post(
            reverse("mainapp:onboarding_ecosystems"),
            {"ecosystem": str(self.platform_a.pk)},
        )
        self.assertRedirects(
            completion_response,
            reverse(
                "mainapp:personal_page",
                kwargs={"username": self.user.username},
            ),
        )

        self.user.refresh_from_db()
        self.assertEqual(self.user.ecosystem, self.platform_a)
        self.assertTrue(self.user.onboarding_completed)
        self.assertSetEqual(
            set(self.user.devices.values_list("pk", flat=True)),
            {existing_device.pk, selected_device.pk},
        )
        self.assertNotIn("onboarding_has_devices", self.client.session)
        self.assertNotIn("onboarding_device_ids", self.client.session)

    def test_incompatible_ecosystem_cannot_complete_onboarding(self):
        selected_device = self.create_device(
            "Selected sensor",
            [self.platform_a],
        )
        self.client.post(
            reverse("mainapp:onboarding_start"),
            {"has_devices": "yes"},
        )
        self.client.post(
            reverse("mainapp:onboarding_devices"),
            {"devices": [str(selected_device.pk)]},
        )

        response = self.client.post(
            reverse("mainapp:onboarding_ecosystems"),
            {"ecosystem": str(self.platform_b.pk)},
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.onboarding_completed)
        self.assertIsNone(self.user.ecosystem)
