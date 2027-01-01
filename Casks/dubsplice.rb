# brew tap mrhexan/dubsplice https://github.com/Mrhexan/DubSplice && brew install --cask dubsplice
cask "dubsplice" do
  version "3.8.19"
  sha256 "ac354272050869a12f8d165158c5285de7c3941abc17b2ddf9b3fc02c069c3cf"

  url "https://github.com/Mrhexan/DubSplice/releases/download/v3.8.19-20270101-mac-1/DubSplice-macOS-arm64.zip"
  name "DubSplice"
  desc "Fit a dubbed audio track to another cut of the same film"
  homepage "https://github.com/Mrhexan/DubSplice"

  auto_updates true
  depends_on arch: :arm64
  depends_on macos: ">= :sonoma"

  app "DubSplice.app"

  caveats "The app is not notarised by Apple. At the first start choose “Open Anyway” under System Settings, Privacy & Security."
end
