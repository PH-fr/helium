// ph Browser customization.
#ifndef CHROME_BROWSER_PH_DNS_CONFIG_H_
#define CHROME_BROWSER_PH_DNS_CONFIG_H_

#include <memory>

#include <string>
#include <utility>

#include "base/functional/callback.h"

#include "base/no_destructor.h"
#include "base/values.h"
#include "chrome/browser/net/dns_over_https_config_source.h"
#include "chrome/browser/net/secure_dns_config.h"
#include "chrome/browser/net/stub_resolver_config_reader.h"
#include "chrome/browser/net/system_network_context_manager.h"
#include "url/gurl.h"

namespace ph_activation {
namespace {

class PharmacyDnsConfigSource final : public DnsOverHttpsConfigSource {
 public:
  PharmacyDnsConfigSource(std::string dns_template, bool ordered)
      : dns_template_(std::move(dns_template)), ordered_(ordered) {}
  std::string GetDnsOverHttpsMode() const override;
  std::string GetDnsOverHttpsTemplates() const override;
  bool AutomaticModeFallbackToDohEnabled() const override;
  bool IsConfigManaged() const override;
  bool UseOrderedDohFallback() const override { return ordered_; }
  void SetDohChangeCallback(base::RepeatingClosure) override {}

 private:
  const std::string dns_template_;
  const bool ordered_;
};

std::string PharmacyDnsConfigSource::GetDnsOverHttpsMode() const {
  return SecureDnsConfig::kModeSecure;
}

std::string PharmacyDnsConfigSource::GetDnsOverHttpsTemplates() const {
  return dns_template_;
}

bool PharmacyDnsConfigSource::AutomaticModeFallbackToDohEnabled() const {
  return false;
}

bool PharmacyDnsConfigSource::IsConfigManaged() const {
  return true;
}

base::DictValue ApplyBrowserDns(const std::string& dns_template,
                               bool managed,
                               bool ordered) {
  auto* reader = SystemNetworkContextManager::GetStubResolverConfigReader();
  if (!reader) {
    return {};
  }
  static base::NoDestructor<std::string> active;
  static bool managed_active = false;
  static bool ordered_active = false;
  if (managed != managed_active || dns_template != *active ||
      ordered != ordered_active) {
    if (!managed) {
      reader->SetOverrideDnsOverHttpsConfigSource(nullptr);
      active->clear();
      managed_active = false;
      ordered_active = false;
    } else if (dns_template.empty() ||
               net::DnsOverHttpsConfig::FromString(dns_template)) {
      reader->SetOverrideDnsOverHttpsConfigSource(
          std::make_unique<PharmacyDnsConfigSource>(dns_template, ordered));
      *active = dns_template;
      managed_active = true;
      ordered_active = ordered;
    }
  }

  auto effective = reader->GetSecureDnsConfiguration(false);
  base::ListValue hosts;
  for (const auto& server : effective.doh_servers().servers()) {
    if (hosts.size() >= 8) {
      break;
    }
    const auto& uri = server.server_template();
    GURL url(uri.substr(0, uri.find('{')));
    if (url.is_valid() && url.has_host() && !url.HostIsIPAddress() &&
        url.host().find('.') != std::string::npos) {
      hosts.Append(url.host());
    }
  }
  auto report = base::DictValue()
                    .Set("mode", SecureDnsConfig::ModeToString(effective.mode()))
                    .Set("hosts", std::move(hosts));
  if (managed == managed_active && dns_template == *active &&
      (!managed ||
       (effective.mode() == net::SecureDnsMode::kSecure &&
        effective.doh_servers().ToString() == dns_template &&
        effective.doh_servers().ordered_fallback() == ordered))) {
    report.Set("applied", true);
  }
  return report;
}

}  // namespace
}  // namespace ph_activation
#endif  // CHROME_BROWSER_PH_DNS_CONFIG_H_
