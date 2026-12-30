# brew tap mrhexan/dubsplice https://github.com/Mrhexan/DubSplice && brew install --cask dubsplice
cask "dubsplice" do
  version "3.8.8"
  sha256 "058e749d4312b3fed831f12f99ed43acb61b273992c27d2582acd7c5e2cdf276"

  url "https://github.com/Mrhexan/DubSplice/releases/download/v3.8.8-20261230-mac-1/DubSplice-macOS-arm64.zip"
  name "DubSplice"
  desc "Fit a dubbed audio track to another cut of the same film"
  homepage "https://github.com/Mrhexan/DubSplice"

  auto_updates true
  depends_on arch: :arm64
  depends_on macos: ">= :sonoma"

  app "DubSplice.app"

  caveats "The app is not notarised by Apple. At the first start choose “Open Anyway” under System Settings, Privacy & Security."
end
