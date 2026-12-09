import React from "react";
import { Composition, registerRoot } from "remotion";
import { Journey } from "./Video";
import timeline from "./timeline.json";

const Root: React.FC = () => (
  <Composition
    id="Journey"
    component={Journey}
    durationInFrames={timeline.durationInFrames}
    fps={30}
    width={1920}
    height={1080}
  />
);

registerRoot(Root);
