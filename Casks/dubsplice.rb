# brew tap mrhexan/dubsplice https://github.com/Mrhexan/DubSplice && brew install --cask dubsplice
cask "dubsplice" do
  version "3.8.6"
  sha256 "ae976a8c6bd26b68b9e7c46c682524ad5c21984fa96f5a75178d73ee8c52cffa"

  url "https://github.com/Mrhexan/DubSplice/releases/download/v3.8.6-20261230-mac-1/DubSplice-macOS-arm64.zip"
  name "DubSplice"
  desc "Fit a dubbed audio track to another cut of the same film"
  homepage "https://github.com/Mrhexan/DubSplice"

  auto_updates true
  depends_on arch: :arm64
  depends_on macos: ">= :sonoma"

  app "DubSplice.app"

  caveats "The app is not notarised by Apple. At the first start choose “Open Anyway” under System Settings, Privacy & Security."
end
